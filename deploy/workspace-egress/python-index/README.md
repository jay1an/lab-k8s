# Managed Python package index (W3/R53)

A small read-through **PEP 503 HTML** cache in front of one trusted HTTPS PyPI
source. It gives managed workspaces a default `pip` index without giving them
public-internet egress, credentials, or an arbitrary URL proxy.

```
workspace Pod (exact app/owner/workspace labels)
  -- TCP 8443 only --> lab-python-index Service
                         -- HTTPS 443 --> trusted PEP 503 root
                                           (default https://pypi.org/simple/)
```

The workspace policy is additive and per-workspace. It does **not** reopen the
R43 public-443 trial. The service does not accept an index URL or file URL from
a client: file URLs are opaque keys registered while the service rewrites a
trusted simple page. Redirects and links are restricted to HTTPS hosts in the
configured allowlist, and every artifact must match the `#sha256=` fragment
from that trusted page before it is served or cached.

## Files

| File | Purpose |
| --- | --- |
| `service.py` | TLS PEP 503 cache, upstream TLS/redirect/host/hash checks, retry, single-flight download, LRU cache. Standard library only. |
| `Dockerfile` | Minimal runtime image template. The base digest is supplied by `render_deploy.py`. |
| `manifests.yaml` | Namespace, service account, PVC, single-writer Deployment, and ClusterIP Service template. References a pre-created TLS Secret; contains no keys. |
| `render_deploy.py` | Build mode renders a Dockerfile plus `service.py`/`build-context.json` from only a base digest. Deploy mode additionally requires an application digest and renders the deploy manifests and policies. Both reject placeholders and invalid digests. |
| `networkpolicies.yaml` | Default-deny index namespace, ingress only from formal managed workspace labels, egress DNS and trusted-source HTTPS. |
| `render_workspace_policy.py` | Renders one exact workspace egress policy; `--withdraw` prints the exact removal command without executing it. |
| `render_trust.py` | Renders a public-CA-only ConfigMap for one workspace namespace. No private key or proxy credential is included. |
| `tests/test_python_index.py` | Selector/withdrawal, cache, TLS/redirect/hash, and real fresh-venv `pip` end-to-end tests. |

## Build and deploy (operations only)

Run these in order from this module directory. Use new empty output directories.
The build stage does not need an application digest; the deploy stage does.

```sh
# 1. Build-only stage: supply the verified base digest and a new empty context.
BASE="sha256:<64-lowercase-hex-base-image-digest>"
BUILD_DIR="$(mktemp -d)"
python3 render_deploy.py --base-image-digest "$BASE" --output-dir "$BUILD_DIR"
# This directory contains Dockerfile, service.py and build-context.json only.
# It deliberately contains no manifests.yaml or networkpolicies.yaml.
docker build --pull=false --file "$BUILD_DIR/Dockerfile" \
  --tag registry.lab.internal/lab-python-index:r53 "$BUILD_DIR"

# 2. Pin the built application digest (from the builder/registry), then render
#    the separate deployment bundle with BOTH real digests.
APP="sha256:<64-lowercase-hex-built-app-digest>"
DEPLOY_DIR="$(mktemp -d)"
python3 render_deploy.py --base-image-digest "$BASE" --app-image-digest "$APP" \
  --output-dir "$DEPLOY_DIR"
# $DEPLOY_DIR now contains Dockerfile, service.py, manifests.yaml and
# networkpolicies.yaml. Do not use a build-only directory as a deploy bundle.
```

`render_deploy.py` refuses placeholders, uppercase/short digests and invalid
format; omitting `--app-image-digest` selects build-only mode and cannot create
`manifests.yaml` or `networkpolicies.yaml`. Supplying an invalid or placeholder
application digest in deploy mode exits nonzero before creating deployment
files. Do not apply the template files with an unrendered image.

1. Use `$BUILD_DIR` as the Docker build context; `COPY service.py` resolves to
   its `service.py`. Pin the resulting digest and use `$DEPLOY_DIR` for review.
2. Issue a TLS certificate whose SAN includes
   `lab-python-index.lab-python-index.svc.cluster.local` (and the short
   `lab-python-index.lab-python-index.svc` if used). Create
   `Secret/lab-python-index-tls` in `lab-python-index` with `tls.crt` and
   `tls.key`. Never commit the private key.
3. Server-side dry-run, then create the namespace/PVC/Deployment/Service in
   order. The cache PVC is single-writer (`Recreate`); do not scale the
   Deployment to multiple replicas against one `ReadWriteOnce` cache.
4. Apply `networkpolicies.yaml`. Verify the index default-deny and the
   workspace-label ingress rule. The index needs public IPv4 TCP/443 for
   `pypi.org`/`files.pythonhosted.org`; if an internal PEP 503 mirror is used,
   adjust the egress destination and the service configuration together.
5. Confirm `/healthz` through the Service with the service CA. No service
   account token is mounted into the index Pod.

Do not apply, modify real DNS/certificates, or change real network policy as
part of this candidate. The manifests are review inputs for a controlled
rollout.

### Trusted source

Default: `https://pypi.org/simple/`, allowed file host
`files.pythonhosted.org`. The service validates the upstream certificate with
the system trust store (or `--upstream-ca` for an internal mirror), validates
the final URL and every redirect against the HTTPS host allowlist, and does not
forward `Authorization`, cookies, or proxy credentials. The service has no
authenticated-upstream mode: use a read-only, unauthenticated trusted mirror if
one is required. It also disables inherited proxy settings via
`ProxyHandler({})`.

To point at an internal mirror, pass `--upstream-root` ending in `/simple/`,
repeat `--allowed-host` (or set the comma-separated `LAB_PYPI_ALLOWED_HOSTS`)
for each trusted file host, and pass `--upstream-ca` when its chain is not in
the image trust store. Do not set a client-supplied URL, and do not use an
authenticated upstream credential path. If the organization already operates a
mature PEP 503 mirror (for example devpi/bandersnatch/Artifactory), point this
cache at that mirror; the workspace strategy remains the same. No such mature
mirror is bundled by this candidate, and the default is the official PEP 503
root over verified HTTPS.

### W1 URL/CA injection

When the service is live, W1 can inject:

```text
LAB_PYPI_URL=https://lab-python-index.lab-python-index.svc.cluster.local:8443/simple/
```

and mount the public CA for that deployment, for example at
`/etc/lab-python-index/ca.crt`. Set the index and trust material in the
workspace environment without writing a proxy password into Home:

```text
PIP_INDEX_URL="$LAB_PYPI_URL"
PIP_CERT=/etc/lab-python-index/ca.crt
REQUESTS_CA_BUNDLE=/etc/lab-python-index/ca.crt
```

`python -m pip` and ordinary `pip` must point at the same workspace Python;
R44's default CPU Python currently has no bundled pip, so W1's environment
image/activation still has to supply a usable workspace `pip`. This service
does not create a venv, register a kernel, or change that baseline.

Render the CA ConfigMap per workspace with:

```sh
python3 render_trust.py --ca /path/to/public-ca.crt --owner "$OWNER_UUID"
```

Only the public certificate is included. Do not use a private key or upstream
password here. If the service is unavailable or no URL is injected, workspaces
keep their existing packages and offline empty-venv behavior; no public index
is silently opened.

### Workspace egress and withdrawal

For a supervised workspace, generate and server-side dry-run the additive
policy:

```sh
python3 render_workspace_policy.py --owner "$OWNER_UUID" --workspace "$WORKSPACE_UUID"
```

It selects exactly `app=coder-workspace`, `lab.example/managed-by=lab-runtime`,
and that owner/workspace UUID pair. DAV Pods (`app=lab-exchange-dav`), archive
or ordinary Pods, other workspaces, and Pods missing the workspace labels are
not selected. It allows only the index namespace/app on TCP 8443; it adds no
public CIDR or port 443 rule.

To revoke that workspace's access, run the printed command (or use
`--withdraw`, which only prints it; this repository never executes Kubernetes
commands):

```sh
python3 render_workspace_policy.py --owner "$OWNER_UUID" --workspace "$WORKSPACE_UUID" --withdraw
```

After removal, restart or wait for the workspace's NetworkPolicy enforcement;
existing Pods do not gain access through another R53 rule. To stop the service
globally, remove the workspace policies first, then the index policy/Service/
Deployment; retain the cache PVC only as long as operations wants the cached
objects. No PVC, Home, NAS volume, database, backup, or DNS object is deleted
by these instructions.

## Supported behavior and limits

- Read-only PEP 503 HTML index: project pages, wheels, source distributions
  with `.whl`, `.tar.gz`, `.zip`, `.tar.bz2`, `.tgz`, or `.tar.xz`, and anchors
  carrying a lowercase `#sha256=<64 hex>` fragment. `data-requires-python` and
  `data-yanked` are preserved. Pip performs dependency resolution, version
  pinning, platform-tag matching, and `--require-hashes` itself.
- No client-supplied URL or arbitrary host proxy; no index JSON API; no PEP 658
  metadata links; no uploads; no authenticated upstream; no VCS/editable/direct
  URL installs; no range requests. Links without a sha256 fragment are omitted,
  so a package whose source page cannot prove an artifact hash is not silently
  served. IPv6 upstream access is not opened by the default policy.
- Cache capacity defaults to 20 GiB and evicts least-recently-used objects.
  URL evidence is retained so an evicted object can be re-fetched and re-hashed;
  a single object larger than the capacity is rejected rather than served
  uncached. Project-page URL evidence is batch-written: a page with 500 links
  performs one mapping write, an unchanged cache hit performs none, and a
  refreshed page prunes links no longer offered. A configurable `--max-urls`
  bound (200,000 default) prevents unbounded evidence growth. Cache is not
  multi-writer; use one replica.
- Simple pages have a refresh TTL (`--page-ttl`, default 300 s). On expiry the
  service asks the trusted upstream for a new page; a verified stale cached page
  is used if that request fails. Link/evidence updates are atomic and preserve
  sha256 validation, so a refresh cannot turn an unverified artifact into an
  allowed one.
- Failed upstream requests use bounded retries for transient network/5xx
  failures and never cache a failed or corrupt object. Concurrent requests for
  one object share one download; URL metadata merges are locked and atomically
  replaced. Errors are JSON with HTTP status and a clear message; a missing
  project with no cached page returns an upstream error.
- TLS is mandatory on both sides of this service. The local tests use
  self-signed certificate fixtures only; production must use the approved
  service certificate/CA and a trusted upstream.

## Local verification

The end-to-end tests run a temporary HTTPS PEP 503 source, self-made wheels,
the service subprocess, and a truly fresh venv. They need a Python with `pip`
and `venv` (the system Python may not have `pip`), plus `openssl`:

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
R53_PYTHON=/path/to/python-with-pip python3 -m unittest discover \
  -s deploy/workspace-egress/python-index/tests -p 'test_*.py' -v
```

Coverage: build-only rendering with a base digest (Dockerfile, service.py,
build-context.json, no deploy manifests), separate deploy rendering with both
digests, missing/invalid application digest rejection, 500-link batch metadata
(one cold write, zero warm writes), cached page refresh/new-version discovery
and stale-link pruning, offline fallback, cold cache and repeat hits,
dependency resolution, version pin and platform matching, `--require-hashes`,
an uncached clear failure, transient retry, concurrent single-flight and
concurrent metadata merge, corrupt artifact rejection, capacity boundary,
TLS trust and untrusted redirect rejection, workspace/index selector
separation, and withdrawal command output. No test contacts a real cluster or
the public internet.

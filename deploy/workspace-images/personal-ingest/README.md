# Personal image artifact ingest (W3/R57)

Internal, read/write-split artifact service for the personal-image flow. It is
not the student API and must not be exposed through the portal. W2 owns the
external `/api/v2/lab/platform/personal-images` API, ownership, admin approval,
CSRF/Idempotency-Key and job orchestration. W1 owns the isolated probe and node
preparation; this service only stores, resolves, validates and serves immutable
OCI content.

## Process and credentials

- Two separate Bearer credentials are read from protected files at startup:
  a write token (W2) and a read token (W1 job). The service rejects empty/same
  tokens. The write token is accepted for artifact metadata, upload, complete,
  retry and revoke; the read token is accepted only for content reads. Neither
  token is accepted for the other role. Tokens are not accepted in query
  strings and are not logged.
- `--tls-cert`/`--tls-key` are optional in the local test harness but production
  deployment supplies the reviewed TLS Secret and requires the protected
  channel. No service account token or Docker socket is mounted.
- The service has no outbound `Authorization`/cookie/proxy credentials. Registry
  resolution is anonymous only. Registry authentication challenges (401/403), a
  redirect, an unlisted repository or a host resolving to a non-public address
  are rejected; no token realm is discovered. The test-only
  `--allow-loopback-registry` flag permits loopback HTTPS and must not be set in
  production.
- `GET /healthz` (and `/readyz`) returns `{"ok":true}` without authentication;
  all `/v1/artifacts...` calls require a credential.

## Internal API

Base path `/v1/artifacts`:

| Method/path | Caller | Result |
| --- | --- | --- |
| `PUT /{id}` | write | Idempotently establish `{owner_id,pool,source,size_bytes?,reference?}`. ID is server UUID; owner and source/reference/size are immutable for an ID. Different immutable request on the same ID is `409`; no rename/overwrite. |
| `GET /{id}` | write | `{id,status,offset,size_bytes,digest?,checks?,reason?,jupyter?,chunk_hashes?}`. `chunk_hashes` lists persisted chunk SHA-256 values only while `status=uploading` and `offset>0`. |
| `PUT /{id}/chunks?offset=N` | write | Sequential 8 MiB chunks (`X-Chunk-SHA256`, lowercase). Tail may be shorter. Duplicate same chunk is safe; conflict returns `409` with the current `offset`, and never advances. |
| `POST /{id}/complete` | write | Accepts a complete upload or asks for registry checking; returns `checking` and checks asynchronously. Identical completion is safe. |
| `POST /{id}/retry` | write | Retries only a `failed` object asynchronously; uses the pinned registry manifest digest and never changes owner/content. |
| `POST /{id}/revoke` | write | Marks `revoked`; rejects chunks/complete/retry and removes content availability unless another verified object references the same digest. |
| `GET /{id}/content?digest=...` | read | Streams the normalized OCI archive only when the object ID, requested digest, verified state and dedicated read credential all match. Digest-only `/content` paths are intentionally not registered. |

Status values are `uploading`, `checking`, `verified`, `failed`, `revoked`.
`verified` means static checks passed only; dynamic probe/preparation is W1.
`checking` is durable work: registry objects start checking automatically after
PUT (W2/W4 need not call `complete`), and upload complete/retry also schedule a
background worker and return immediately. GET observes the eventual
verified/failed state; checking objects are re-queued after a process restart.
Registry tags are pinned before blob download and retries use the pinned digest.
Reason strings are short and safe; internal paths, credentials, payloads and
repository auth details are not returned.

Storage limits and expiry are configurable (`--max-object-bytes`,
`--max-owner-bytes`, `--max-total-bytes`, `--upload-ttl`, `--failed-ttl`,
`--max-unpacked-bytes`, `--max-layer-bytes`, `--max-files`, `--max-layers`,
`--rate-limit`, `--rate-burst`). Chunk bytes are fixed at 8 MiB. Every object
has private metadata and an upload file under a UUID; content blobs are shared
by normalized manifest digest only while referenced by a verified object,
and authorization/revocation remains per object. Expired incomplete/failed
objects are cleaned atomically; quota/disk errors do not advance offset.

Recommended first deployment values: max object 2 GiB, per-owner 5 GiB, total
20 GiB, upload/failed TTL 24 h, unpacked 4 GiB, per-layer 2 GiB, 100k layer
files, 512 layers, PVC 25 GiB, single replica. Rate limiting is off until W2/W1
load is measured. These are recommendations, not live measurements.

## Image formats and validation

Supported: one-image Docker save tar, OCI archive, single OCI/Docker manifest
or a single-platform index with exactly one `linux/amd64` manifest. Unknown
formats, multiple images, schema-1 manifests, auth-required registries,
redirects, private hosts, uploads claiming another owner, special devices,
path escapes, dangerous links, corrupt tar/gzip, duplicate/ambiguous paths,
resource-limit violations, missing `/bin/sh`, empty or root runtime `User`, and
known sensitive environment/label keys are rejected with safe reasons.

Both upload and registry paths produce canonical OCI: `oci-layout`,
`index.json`, and `blobs/sha256/...`; Docker-save and OCI inputs with the same
semantic config/layers produce the same manifest digest. Config rootfs diff IDs,
layer descriptors, compression, config architecture/os, and layer tar semantics
are verified. Sorted/canonical JSON and deterministic tar headers are used for
the normalized manifest/index; config JSON is canonicalized. Layer symlinks are
allowed only with safe targets; hardlinks may not escape; outer packaging may
not contain links or devices. Image layers are never unpacked to the host, and
no entrypoint is executed. The static required file check is `/bin/sh`; full
shell/tool/Python/Jupyter checks are W1's isolated probe, not replaced here.

## Deployment

Deployment files are templates until rendered with real digests:

```sh
python3 render_deploy.py --base-image-digest sha256:<base> \
  --app-image-digest sha256:<built-app> --output-dir /path/to/rendered
```

Build the image on the approved builder, pin its digest, create:
- `Secret/lab-personal-ingest-tokens` with `write.token` and `read.token`;
- `Secret/lab-personal-ingest-tls` with service cert/key;
- optionally configure the allowlisted registry prefix/CA (zero allowlist is
  the safe default; registry-source objects then fail closed).

Then server-side dry-run and apply `manifests.yaml`, followed by
`networkpolicy.yaml`. Namespace `lab-personal-ingest` is default-deny; only
W2 and W1 job namespaces carrying `lab.example/r57-personal-ingest-caller=true`
may reach TCP 9443. Do not label student/workspace/DAV/archive namespaces.
Index egress is DNS plus reviewed registry TCP 443; the resolver additionally
restricts destinations. The service has one writer/PVC; do not run multiple
replicas against this local store.

Health endpoints are `/healthz` and `/readyz`. The Deployment probes HTTPS
9443. For cleanup, revoke the object through W2/W3 (which removes its content
reference), and let expired incomplete/failed objects be cleaned by the TTL;
never delete shared PVC/Home/NAS data. To roll back, remove workspace/portal
access first (W2 feature), delete the W3 NetworkPolicy, Service and Deployment,
and retain the PVC only according to the approved retention decision. This
candidate changed no live object, DNS, certificate, NAS or database.

## Samples and local tests

`sample_image.py` builds tiny non-executed linux/amd64 OCI/Docker-save fixtures
for W1/W2 contract tests. `samples/internal-api.json` contains request/response
shapes for 201/200/409/403, failed/retry, revoked and object-scoped read-only
content. `local_harness.py` starts an isolated loopback service and prints a
connection JSON with base URL and token file paths (no production access):

```sh
python3 local_harness.py --connection-file /tmp/r57-local.json
# In another shell, use base_url and read the generated write/read token files.
```

The local harness uses HTTP on loopback by default; pass `--tls-cert`/`--tls-key`
for a local HTTPS run. It creates only a temporary store and mode-0600 tokens;
delete its directory after the integration session. For registry-source tests,
the unit suite starts its own loopback HTTPS registry; production registry
allowlist/CA must be explicitly configured.

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
python3 -B -m unittest discover -s deploy/workspace-images/personal-ingest -v
```

Tests use only loopback HTTPS registry/TLS fixtures and small self-made images;
they do not contact a real registry, cluster, Docker daemon, account or NAS.
They cover real HTTP upload, asynchronous registry auto-resolution without
complete, delayed checking across process restart, duplicate chunks/completion,
tampering, concurrency, rate limiting, expiry, two-owner quota and PUT replay,
revocation/late-result cancellation, unauthorized/digest-only reads, registry
allowlist/auth/redirect rejection, tag pinning and retry, Docker/OCI
normalization, path/link/device/config/diff-ID/resource checks and object-scoped
content readback. The current environment's Python must have the
standard library (all tests use `sys.executable`; no external Python package is
needed beyond stdlib and `openssl` for the loopback certificate fixture).

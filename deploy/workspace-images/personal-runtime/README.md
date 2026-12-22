# R57 personal image job runtime

`r57-image-job` is the fixed W1 stdin/stdout command. It reads one JSON request
`{action,id,digest,pool}`, returns one JSON object and exits nonzero on failure. In production
`LAB_R57_W2_URL` (HTTPS), `LAB_R57_W2_TOKEN_FILE`, `LAB_R57_ARTIFACT_DIR` (or an operator
adapter) supply the W2 job and W3 artifact; tokens are read from protected files and never
logged or passed in argv. No image default entrypoint or shell command is run on a worker
host. A controlled execution adapter must be configured; tests use a local fake executor and
`LAB_R57_JOB_DIR`/`LAB_R57_ARTIFACT_DIR`.

`oci.py` verifies OCI archives and Docker save tar inputs without extracting them: manifest
digest, linux/amd64 config, config/layer digest and size, archive/layer path safety, no
symlinks/special devices. `runtime.py` validates job id/action/digest/pool/node set, current
lease, artifact digest, probe checks and all-node prepare readiness; partial node failures
never return ready. Prepare returns `image_ref=lab.local/personal@sha256:<digest>` and nodes;
idempotent node preparation is adapter-owned. Revoke/cleanup must be explicit and must not
delete other users/in-use caches. The production node adapter must use trusted node config and
fixed CRI/cache actions; this module has no privileged or host CRI implementation and never
touches real nodes.

Fixture/tests create synthetic OCI archives and fake nodes. T4 driver/CUDA/Torch actual values
must be supplied by the field probe; missing/unobserved checks are reported unverified, never
fabricated. No network, real credentials, NAS, cluster or host runtime is used.

`render_r57.py` is the offline CPU/T4 active-template render check. It accepts a rendered
`main.tf`, the selected official image, optional personal-id plus trusted helper values, and
refuses templates lacking the R57 personal-image contract or personal ids without a matching
digest-pinned helper ref/Boolean jupyter field. It is the local counterpart to central
`stage.py`/`online.py` regeneration; those scripts remain the production generators and are
not modified.

## R57-02 production wiring and second-round fixes

- Protocol requests now require a one-time `lease_id` UUID in addition to `{action,id,digest,pool}`.
  The W2 query includes `lease_id`; responses/results carry the same lease. Missing/wrong/expired
  leases, changed node sets and revoked jobs are refused. Prepare preserves the probe's `jupyter`
  flag and rechecks the lease/node set before and after node work.
- Production config uses `LAB_R57_W2_URL`/`LAB_R57_W2_TOKEN_FILE` and
  `LAB_R57_W3_URL`/`LAB_R57_W3_TOKEN_FILE`; `HttpArtifact` streams W3
  `/v1/artifacts/{id}/content?digest=...` to a temporary file and verifies OCI there, never
  assumes a local file or loads a whole layer in RAM. `oci.py` streams archive members/layers
  through temporary files and verifies each gzip/uncompressed diff_id against config rootfs.
- `ControlledExecutor` is the production-shaped adapter: it invokes two fixed configured helper
  executables with fixed JSON stdin actions (`probe`/`prepare`), no shell, no privileged Pod and
  no host socket; helpers are absent by default and must be installed/validated by the
  coordinator. Local tests use fake helpers only. Real isolated probe/CRI preparation remains
  field work; no local dict/cache is treated as node evidence.
- `render_r57.py --template ... --template-env ... --output ... --output-env ...` now applies the
  R57 parameter/locals/gate/env/image changes to a CPU/T4 active-template copy, preserves
  R50/R53/R54 fragments, validates the trusted helper selection and updates the R53 digest to
  `local.effective_image`. It refuses templates that cannot receive the contract or personal IDs
  without trusted helper fields and does not modify central/production templates.


## R57-03 installable helpers and artifact transfer

- Installable restricted executables: `r57-probe-helper`/`probe_helper.py` and
  `r57-node-helper`/`node_helper.py` (plus shared `helpers.py`). Protected JSON config files are
  named by `LAB_R57_PROBE_CONFIG`/`LAB_R57_NODE_CONFIG`; config holds W2 URL/token-file paths,
  fixed `ctr` path/namespace and the probe UID/GID or node name. They query W2
  `/internal/r57/jobs/{id}?action&digest&lease_id` themselves, verify lease/expiry/action/digest/
  node membership before and after work, and verify the received OCI artifact digest/content.
  Probe runs a fixed `/bin/sh -c` script through `ctr run --read-only --net-host=false
  --privileged=false --user <uid>:<gid>` with only tmpfs `/tmp`/`/run`; no host mounts, socket,
  credentials or default image entrypoint. Node helper imports the artifact via fixed `ctr
  images import` and verifies the exact CRI inspect digest/architecture; `ControlledExecutor`
  invokes it per target node and requires every node result. Real node transport (node-side
  dispatcher/agent) and containerd/ctr field behavior remain deployment prerequisites; tests use
  fixed standard-tool doubles and a loopback W2 HTTP server only.
- `render_r57.py` now replaces embedded R53 `lab_env_digest_hex` expressions with
  `local.effective_image` and guards official T4 digest assertions with `LAB_ENV_PERSONAL_IMAGE_ID`
  so official digest/fixed Python paths are not enforced for personal images. Tests cover CPU/T4
  copies with sentinel R50/R53/R54 fragments.
- CLI production artifact downloads are streamed to a protected temporary file and deleted in a
  `finally` block; the helper receives that file path as the protected transfer. No whole archive
  is passed via JSON memory. No production environment flag switches to FakeExecutor; test-only
  `LAB_R57_JOB_DIR`/probe result is never accepted by the installable helpers.

## R57-04 node dispatch and probe fixes

- Probe checks only pool-applicable required capabilities: CPU requires shell/python/pip/venv/
  coder tini and treats missing Jupyter as capability false only; T4 additionally requires
  GPU driver, Torch and a real CUDA tensor operation (`cuda_compute`). Missing required checks
  produce `ok=false`/short reason, not a false pass.
- Probe uses `ctr images import` without unsupported inspect flags, a dedicated configured
  namespace, CPU/memory limits, `--gpus` only for T4, timeout cleanup and fixed `/bin/sh -c`
  probe script. Prepare verifies `ctr images inspect` without `--platform`, uses
  `crictl inspecti --output json` for separate CRI visibility, reconstructs
  `lab.local/personal@sha256:<digest>` from the trusted digest, and rejects missing node
  identity/bytes.
- `ControlledExecutor` requires a per-node helper mapping (`LAB_R57_NODE_HELPERS` JSON path;
  one-node `LAB_R57_NODE_HELPER` fallback) and rejects missing or duplicate helper endpoints.
  Each helper receives `--node`, its own protected config and the authorized artifact; the
  node-helper `--node` is no longer ignored. Two local independent helper endpoints are covered
  by tests; real node-to-helper transport remains deployment work.
- Renderer guards the full official T4 digest/stack/pth block with an HCL-escaped
  `$${LAB_ENV_PERSONAL_IMAGE_ID:-}` and detects env declarations by block name, not substring
  presence; central `render03.py` reproduction now passes CPU/T4 syntax and embedded digest.

## R57-05 cold-cache naming and strict CRI checks

- Probe/prepare create the exact `lab.local/personal@sha256:<trusted digest>` reference via
  `ctr images import --base-name lab.local/personal --digests --platform linux/amd64` (no
  date-name/tag guessing). An existing reference is inspected first and a wrong target is
  rejected rather than overwritten; repeated correct imports are idempotent. The helper also
  accepts an authorized W3 pull (`w3_url`/`w3_token_file`) so an independent node does not need
  access to the controller's temporary artifact path.
- Target parsing requires `target.digest` exactly and `target.platform` linux/amd64; missing or
  malformed hierarchy is refused. CRI visibility uses `crictl inspecti --output json` and
  requires the exact full reference in `status.repoDigests` (optional `status.id` must match if
  present); annotation/substring matches are not accepted. `ctr images inspect --platform` and
  `ctr containers rm --force` are not used; cleanup is `ctr containers delete` and cleanup
  failures are reported in probe evidence.
- Probe limits CPU/memory and T4 GPUs, uses a dedicated configured namespace, removes the
  temporary container even on failure/timeout, and uses a W3-pulled or protected local artifact
  with cleanup. Helpers reject wrong payload image_refs and reconstruct from the trusted digest.
- Node helper `--node` selects the configured node identity; `ControlledExecutor` requires a
  distinct helper endpoint per target node and rejects missing/duplicate mappings. Local tests
  with stateful fake ctr/crictl cover cold cache, import, duplicate inspect, wrong target,
  wrong/absent repoDigests, lease/expiry, partial nodes and remote-style W3 pulls.

## R57-06 containerd 2.3.6 and CRI config-ID alignment

- `_ensure_ref` no longer treats `ctr images inspect`/`--content` as JSON. It parses
  `ctr images list` (or `ls`) columns REF/TYPE/DIGEST/SIZE/PLATFORMS/LABELS: query failure,
  malformed/duplicate rows, existing wrong digest/media type are refused; only a true no-record
  result triggers `images import --base-name lab.local/personal --digests --platform linux/amd64`,
  followed by an exact re-list. `oci.verify_archive` now returns the verified config digest;
  CRI `status.id` (when present) is checked against that config digest while
  `status.repoDigests` is independently checked against the full manifest reference.
- Probe namespace is normalized at entry: absent defaults to `lab-r57-probe`; whitespace,
  `k8s.io`, `default` are refused; query/import/run/cleanup all use the same normalized
  namespace. Prepare always uses `k8s.io`. Cleanup uses actual `ctr containers delete` and
  reports failures.
- Production `r57-image-job` (`cli.py`) has no file/fake executor environment branch and
  requires W2/W3 HTTPS + controlled helper configuration. File/fake protocol is isolated in
  `cli_test.py` for tests only; missing production configuration fails rather than simulating
  success.
- Helper tests use stateful list/import doubles (cold cache, existing wrong target, duplicate
  rows, tree/inspect not JSON), strict target/CRI checks, config digest and two independent
  node helper endpoints/W3 pull.

## R57-07 Linux layer links

- Layer validation now permits safe image-internal links while validating them against a virtual
  image root: relative symlinks (`etc/os-release -> ../usr/lib/os-release`), absolute symlinks
  interpreted at image root (`bin -> /usr/bin`), root-internal hardlinks, merged-/usr layouts and
  legal directories. Path/link targets that ascend above the root, symlink/hardlink cycles,
  escaping hardlinks, and device/FIFO special members are rejected. No host path resolution or
  extraction occurs; outer OCI archive members still must be regular/dir and never symlinks.
  Manifest/config/layer digests, gzip diff IDs, config architecture and resource-bounded streaming
  remain enforced.

## R57-08 Linux layer root entries

- Layer member names now normalize legal relative prefixes (`./bin/sh`) and a directory named
  `.`/`./` represents the image root. Only a directory may represent root; root as a regular
  file/symlink, empty names, absolute paths, `..` traversal, `//`/illegal variants, duplicate
  normalized paths and special devices are rejected. Link indexes use the normalized names;
  all prior safe-link/escape/cycle and digest/diff-id checks remain. Outer OCI archive name
  constraints are unchanged. The official normalized archive passes joint runtime checks.

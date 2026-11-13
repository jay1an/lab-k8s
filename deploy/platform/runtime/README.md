# Rebuildable Coder and telemetry runtime

The pilot currently injects `/usr/local/bin/coder`, `terraform` and a provider
mirror into a 2 GiB `emptyDir` by hand, behind a `ready` gate. Replacing the Pod
loses 617 MB of binaries and 25 MB of providers, and the Coder control plane
cannot start until an operator refills them. This package turns that into a
reproducible image.

## What the worker delivers, and what it does not

- `build-pack.py` takes the **final** Linux amd64 executables and provider
  mirror supplied by integration, verifies the ELF architecture, records
  SHA-256 for every file, and writes an immutable build context.
- `Dockerfile` builds a non-root runtime image from that context, re-verifying
  the payload inside the image.
- `terraformrc` installs providers only from the in-image mirror.
- Building, pushing, importing into containerd and switching the Deployment are
  integration steps (joint acceptance). The worker does not build or push.

## Inputs

| Input | Source | Check |
| --- | --- | --- |
| Coder binary | the pinned `v2.38.7+lab.local.password` release | ELF x86-64 executable |
| Terraform | the same archive used by the pilot | ELF x86-64 executable |
| Providers | `terraform providers mirror -platform=linux_amd64` output | existing directory, every file hashed |

The archived Mac arm64 tools must not be used. The builder refuses non-amd64
ELF files rather than producing an image that cannot start.

## Commands

```sh
python3 deploy/platform/runtime/build-pack.py \
  --coder /path/to/coder --terraform /path/to/terraform \
  --providers /path/to/provider-mirror \
  --output /srv/lab-platform/runtime-pack-<revision> \
  --image-ref registry.lab.internal/coder-runtime:<revision>

python3 deploy/platform/runtime/build-pack.py --verify /srv/lab-platform/runtime-pack-<revision>

# integration side, with the organization's builder
docker build -t registry.lab.internal/coder-runtime:<revision> /srv/lab-platform/runtime-pack-<revision>
docker push registry.lab.internal/coder-runtime:<revision>
```

The output directory must be outside the checkout and must not already exist,
so a pack is never overwritten in place.

## Deployment contract

- Pin the image by digest (`@sha256:...`), not by tag, and import it into the
  node cache before rolling the Deployment.
- The Pod runs as UID/GID 1000 with a read-only root filesystem; only
  `/home/coder` (state/cache) needs a writable mounted volume.
- Keep `HOME=/home/coder` and `TF_CLI_CONFIG_FILE=/etc/lab-runtime/terraformrc`.
- The `ready` file gate is no longer required: the image either starts or fails.
- The node telemetry images should be built from the same pinned base and
  `manifest.json` pattern, so a rebuilt telemetry Pod needs no manual upload.

## Acceptance (joint)

1. `sha256sum -c SHA256SUMS` inside the built image passes.
2. `coder version` and `terraform version` run as UID 1000 in the image.
3. Replacing the Coder Pod with no manual copy restores login, templates and
   workspaces; record the new Pod UID and the image digest.
4. `terraform init` in a workspace build succeeds with the network blocked to
   the public registry, proving the mirror is used.
5. Rollback: keep the previous image digest and the previous Deployment
   revision; roll back with `kubectl rollout undo` and do not touch the database.

## Deliberate limits

- The base image is the already-cached glibc image; a slimmer base can replace
  it later without changing the contract.
- No image signing or SBOM is produced here; the builder records per-file
  digests so signing can be added by integration.
- The telemetry binaries live in `deploy/coder-pilot/cluster-dashboard` and are
  out of this worker's directory scope; their pack follows the same pattern and
  needs the coordinator's build wiring.

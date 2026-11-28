# R26 diagnostics image handoff (W1 -> W3, prepared not applied)

Source handoff: `9220f1c`; archive `/home/jay1an/coder/target-r26/cpu-dev-diag.oci.tar`
(1,745,814,528 bytes). The **manifest** reference is:

`lab.local/cpu-dev-diag@sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737`

Do not use the earlier `3b6ad56f` image-config ID or `44897…` archive SHA as the image ID.
New environment ID: `cpu-dev-diagnostics-r26`. The existing active template version
**e283bcd3-5c8e-4445-bac7-a6ee7b1b9101** must continue to point at its old environment ID/image.

## Prepared source inputs

- `profiles/environment-catalog-r26.yaml`: old `cpu-vscode-web-v4-145-2` entry unchanged plus
  the new diagnostics entry.
- `profiles/cpu-dev-diag-r26.tfvars`: image digest fallback, 1 CPU/2 GiB defaults, env catalog
  supplied at publish time, gateway `.205`, VSCode enabled, and the explicit
  `environment_jupyterlab` map (new env true, old env false).
- `main.tf`/`scripts/ensure-dev.sh`: no image-specific logic; old catalog remains valid.

## Operator import (not W3)

On both compute nodes, using the existing approved containerd/import window (no new installer):

```sh
ctr -n k8s.io images import --digests --all-platforms \
  /home/jay1an/coder/target-r26/cpu-dev-diag.oci.tar
ctr -n k8s.io images list | grep 'lab.local/cpu-dev-diag@sha256:9dac2333'
```

Verify the manifest digest and linux/amd64; do not rebuild the image. If the archive import
tool requires root, the coordinator performs it; W3 does not sudo/import.

## New template version (same template ID, not active)

Use the existing controlled publisher/API path with:

- template ID `68050cc3-94a0-4f31-95ba-8cefacb957fd`;
- `--var-file deploy/coder-pilot/workspace/profiles/cpu-dev-diag-r26.tfvars`;
- `--image-catalog deploy/coder-pilot/workspace/profiles/environment-catalog-r26.yaml`;
- `--default-environment cpu-dev-diagnostics-r26`;
- a **new tar of the current source** (includes ensure-dev and personal disk metadata),
  never an old source file_id.

Before switching active, add the new version ID to the Policy whitelist while `e283bcd3-…`
remains allowed; read back catalog entries so the old env ID still maps to the old image.
Do not activate, restart a1/a2, or create/enable a template in this task; W5 independently
verifies read-only root and unprivileged ping after a real test workspace is created.

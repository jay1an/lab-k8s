# R37 `lab-gpu-t4` template package

Independent T4 workspace template for the controlled `lab-gpu-t4` rollout.
Uses the verified cached image `lab.local/gpu-dev@sha256:c6520313...`, one
Tesla T4 per workspace, 1 vCPU / 2 GiB, JupyterLab, VS Code, Web Terminal,
SSH, the existing Longhorn Home, and read-only `/datasets`/`/models` claims
from the admin `public_volume_claims` map.

- `gpu_type_id` is a non-mutable Coder parameter with only
  `tesla-t4-16gb`; `gpu_parameter_guard` rejects any other value before the
  Policy helper/reservation.
- GPU model, node selector, visible/nominal memory and card count remain
  Policy helper decisions. The template does not accept a member-supplied
  model/selector and never sets `NVIDIA_VISIBLE_DEVICES=all`.
- `gpu_runtime_class = "lab-nvidia-workspace"` uses the independent
  RuntimeClass (handler `nvidia`, no RuntimeClass scheduling toleration).
  CPU/zero-card builds have `runtimeClassName=null`.
- `pool_label_key = "lab.example/pool"`, `gpu_pool = "gpu-standard"` provide
  the repeatable pool selector; only the two verified T4 nodes are labeled.
- `public_volume_claims` is admin-controlled and can be empty; fill only
  server-approved owner -> models/datasets mappings. The profile has an empty
  map until W2 supplies the approved test identities.
- `pilot_owner_ids` is the administrator-supplied set of eligible Coder UUIDs.
  Set it in the Coder import inputs. The owner check applies at workspace start
  and precedes the Policy reservation; stop and deletion remain available for cleanup.

## Verification

```sh
cd deploy/candidate-artifacts/r37-gpu-t4
terraform init -backend=false
terraform test -filter=tests/lab_gpu_t4.tftest.hcl
sh tests/test_gpu_pool_labels.sh
python3 tests/test_build_package.py
python3 build_package.py --out dist/lab-gpu-t4.tar.gz
```

Expected: 4 Terraform cases (approved T4, unlisted owner rejection, wrong model guard, CPU branch) pass;
label script checks role/GPU and `<none>`/conflict handling. No-grant rejection
is Policy/helper-side and is not simulated by this template fixture.

Actual image import, W2 pool/approval mapping, template version publication,
RuntimeClass/node label application and real T4 workspace are operator/central
operations.

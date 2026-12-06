# R38 CPU / standard GPU / premium GPU templates

Baseline: central `6d3b588`. Reuses the current workspace module and the
verified cached GPU image `lab.local/gpu-dev@sha256:c6520313...`.

| Template | Profile | GPU pool | Approved model IDs | GPU card |
|---|---|---|---|---|
| `lab-cpu-small` | `profiles/cpu-small-r38.tfvars` | none | none | 0 |
| `lab-gpu-t4` (standard) | `profiles/lab-gpu-standard-r38.tfvars` | `gpu-standard` | `tesla-t4-16gb` | 1 |
| `lab-gpu-premium` | `profiles/lab-gpu-premium-r38.tfvars` | `gpu-premium` | `rtx-4090-24gb` placeholder; no registered devices | currently unavailable |

GPU tiers share one `main.tf`. `approved_gpu_type_ids` and
`environment_gpu_models` are trusted admin inputs; the member selects only an
approved model and compatible environment. `gpu_type_id` is a non-mutable Coder
parameter; `gpu_parameter_guard` and `gpu_environment_guard` fail before the
Policy helper. GPU model/selector/memory/count still come from Policy. The
independent `lab-nvidia-workspace` RuntimeClass is used; CPU and zero-card
builds use `runtimeClassName=null`.

`pilot_owner_ids` remains the administrator-supplied R37 test-account allowlist
and permits stop/delete cleanup. `public_volume_claims` is admin-controlled and
empty until W2 supplies approved owners.

## Verify/build

```sh
cd deploy/candidate-artifacts/r38-gpu-tiers
terraform init -backend=false
terraform test -filter=tests/lab_gpu_tiers.tftest.hcl
sh tests/test_gpu_pool_labels.sh
python3 tests/test_build_package.py
python3 build_packages.py
```

The Terraform cases cover an approved standard-tier choice among two synthetic
models, wrong model, wrong environment, unlisted owner and the CPU branch.
No-grant and capacity are Policy/helper checks; final W2 mappings and real
premium hardware remain a joint release dependency.

RuntimeClass/node label files are under `cluster/`; apply only from the
operator terminal.

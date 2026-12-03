# R35 independent single-T4 GPU pilot template

Importable Coder template package for owner `r22a`
(`0a985f29-705f-46bb-bf6d-caf0e8915d62`), 1 vCPU / 2 GiB / one Tesla T4.
CPU template `68050cc3` and its active version are untouched.

## Contents

- `main.tf`: the current unified workspace module plus a trusted-owner guard.
  `pilot_owner_ids` defaults to the r22a UUID (admin/template input, not a member
  parameter). `terraform_data.pilot_owner_guard` fails a real build for every
  other owner; `data.external.lab_policy_admit` has `depends_on` on the guard,
  so the Policy helper/reservation cannot run for a rejected owner. Template
  import has no build identity and is allowed to plan so the version can be
  created.
- `pilot.tfvars`: cached GPU image digest, image catalog, Jupyter/VSCode, Home,
  public read-only models/datasets, 1 CPU/2 GiB, one T4, GPU pool/model.
- `gpu_type_id` is a non-mutable Coder parameter with exactly one option,
  `tesla-t4-16gb`; every real build therefore records both `gpu_count` and
  `gpu_type_id`, and `gpu_parameter_guard` rejects any non-approved value before
  the Policy helper. It is ignored for a zero-card build (which remains CPU).
- `scripts/`: all current workspace scripts (monitor, status, ensure-dev, etc.).
- `profiles/gpu-t4-r33.tfvars`: reference profile.
- `tests/owner_guard.tftest.hcl`: positive owner, import bypass, other-owner
  failure.

GPU model/node selector and count are still supplied by Policy through the
helper; the template never trusts a member-supplied model/count and never sets
`NVIDIA_VISIBLE_DEVICES=all`.

## Verify

```sh
cd deploy/candidate-artifacts/r35-gpu-template
terraform init -backend=false
terraform test -filter=tests/owner_guard.tftest.hcl
python3 tests/run_policy_params.py --w2 /home/jay1an/coder/development
python3 build_package.py --out dist/r35-gpu-template.tar.gz
```

Expected: 5 passed; the other-owner run fails only
`terraform_data.pilot_owner_guard`; the wrong-type run fails
`gpu_parameter_guard`; zero GPU stays CPU; import bypass and pilot pass. The
Policy params test proves the real parser accepts the approved T4 parameters
and ignores `gpu_type_id` for a zero-card build. Build tar
excludes `.terraform`, state and lock/state files.

## Import (operator, after image cache/Policy grant)

Use the existing trusted publisher with this package as `--template-dir`, the
`pilot.tfvars` as `--var-file`, free-gate mode because template RBAC is not
enabled, and the actual Coder admin/member credentials. The owner guard is the
pre-reservation restriction; do not enable RBAC/ACL assumptions or publish the
CPU template. Actual image import, Policy GPU grant/budget, template creation
and a live CUDA workspace remain central/user operations.

The package contains no real credentials, UUIDs beyond the approved owner and
no cluster state.

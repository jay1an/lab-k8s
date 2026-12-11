# R42 domain templates

Baseline: central `8e0c022`. Two new versions keep the existing CPU/T4
template IDs, images/environment catalog, CPU/memory/GPU parameters,
Longhorn Home and NAS claims. Only the public access host and CA inputs change.

| Template | profile | image | access host | private CA |
| --- | --- | --- | --- | --- |
| `lab-cpu-small` | `profiles/r42-cpu.tfvars` | CPU `8b4e536d...` | `coder.lab.apple1ab.site` | none |
| `lab-gpu-t4` | `profiles/r42-gpu-t4.tfvars` | GPU `c6520313...` | `coder.lab.apple1ab.site` | none |

Both set `coder_ca_config_map = ""`; the old `lab-coder-ca` ConfigMap and
`/etc/coder-ca` mount disappear. The Agent download/registration hostname is
the Coder public origin; hostAliases maps the new hostname to .205. Image system
CA trust was checked (see `IMAGE-TRUST.md`).

## Render/build

```sh
terraform fmt -check main.tf profiles/r42-cpu.tfvars profiles/r42-gpu-t4.tfvars
terraform test -filter=tests/domain.tftest.hcl
python3 tests/test_package.py
python3 tests/test_release_gate.py
python3 build_packages.py
```

`dist/lab-cpu-small.tar.gz` and `dist/lab-gpu-t4.tar.gz` carry the matching
top-level effective `pilot.tfvars` and unpackable directory entries. Import with
the normal Coder template version flow; the real new version UUIDs must be
filled into `release/template-versions.example.json` (or a copy) before the
release gate accepts them. The example UUIDs are synthetic.

## Migration / rollback

See `MIGRATION-blush-mollusk-13.md`. Old versions remain untouched for rollback;
new profiles never mount the old private CA. `release/validate_release.py`
rejects unregistered versions, the old host and unknown templates.

## Not executed

No Coder template publication, no workspace stop/start, no cluster apply. Live
active version UUIDs, build, PVC/PV, Agent/VS Code/Home checks and the
`blush-mollusk-13` migration are coordinator-window operations.

# R27 environment-aware Jupyter handoff (admin input; prepared only)

Template `68050cc3-94a0-4f31-95ba-8cefacb957fd`; active version
`793165ff-3608-4b4d-84b0-d56644bdb93b`; old env `cpu-vscode-web-v4-145-2`
(`8b4e…`), new env **`cpu-dev-diagnostics-r26`** (`9dac…`, fixed manifest).

## Variable

```hcl
environment_jupyterlab = {
  "cpu-vscode-web-v4-145-2" = false
  "cpu-dev-diagnostics-r26" = true
}
```

- Name: `environment_jupyterlab`; type `map(bool)`; default `{}`.
- When `image_catalog` is non-empty, only an exact selected-environment entry enables Jupyter;
  a missing key means false. The old global `enable_jupyterlab` remains the fallback only when
  no catalog is used. This preserves legacy semantics without unconditionally enabling Jupyter
  on the old VSCode-only image.
- Keys must be approved `image_catalog` IDs; no user input can set image/path/namespace/
  permissions. `enable_vscode_web = true` remains global and keeps VSCode for both envs.
- No new user parameters; five Chinese parameters unchanged.

## Prepared inputs

- `profiles/environment-catalog-r26.yaml`: old image unchanged + new diagnostics image with
  exact ID `cpu-dev-diagnostics-r26` (no dotted date ID).
- `profiles/cpu-dev-diag-r26.tfvars`: 1CPU/2GiB, VSCode true, Jupyter legacy false, the map
  above, gateway `.205`, no Scratch.
- `tests/catalog.tftest.hcl` asserts old env: no Jupyter script/app, VSCode present; new env:
  both Jupyter script/app + VSCode; Jupyter app URL
  `http://127.0.0.1:18888/@member/review.workspace/apps/jupyterlab`.

## Launch shape (existing logic reused)

`/opt/jupyterlab/bin/python -m jupyterlab --no-browser --ServerApp.ip=127.0.0.1
--ServerApp.base_url="${local.jupyter_app_path}/" --ServerApp.port=18888
--ServerApp.root_dir="$HOME" --IdentityProvider.token= --LabApp.extension_manager=readonly`;
owner-only `coder_app` with subdomain setting, same base path for `/api/status` healthcheck.
No runtime pip/download, no extra privileges; Home/tmp writable, root read-only.

## Publication (operator, not W3)

Create a **new version of the same template ID** with the prepared catalog/profile; do not
repoint old environment IDs or change immutable meaning. Add the new version ID to the Policy
whitelist while the current active version remains allowed; read back both catalog entries;
only then activate. Existing blush/other workspaces need a user-chosen update to receive the
new app; no instant entry, no automatic workspace update/restart.

W3 prepared and tested only; no template/version/activation or user workspace change.

# Student workspace Python environment

`student_env.py` creates one persistent environment per `(workspace UUID, base image digest,
Python ABI)` under `$HOME/.lab-env/workspaces/<workspace>/<digest-hex>/<abi>/`. It never copies
the base image's Torch/CUDA/Jupyter packages: a `lab-base.pth` in the environment's own
site-packages references base sites, so the environment's personal packages take precedence and
base packages remain read-only. A per-environment `pip` is required and verified; if missing or
`ensurepip` fails, setup fails explicitly and never falls back to system pip or the network.

Environment creation is locked, uses a unique temporary/partial directory pattern at the final
absolute path (venv shebangs stay valid), and marks completion with `lab-env.json`. Existing
valid environments are reused. Corrupt, partial or failed environments are renamed to
`*.broken-*` / `*.failed-*` / `*.previous-*` and retained; old image-digest and ABI directories
are never deleted. `image_digest` validation pins a full `sha256:` digest. Base changes create a
new directory, not a rewrite. New-environment commands set `PIP_NO_INDEX=1` and
`PYTHONNOUSERSITE=1`; no network is used for ensure. Optional `LAB_PYPI_URL` is a credential-free
HTTPS `/simple/` URL exported only for later controlled installs, not stored in Home.

`export` writes `requirements.txt` plus a JSON manifest; `rebuild --manifest --wheelhouse` uses
pip with `--no-index --find-links` and quarantines the prior environment as `.previous-*` before
rebuilding. `install-wheels` is offline-only. `profile` adds an idempotent dynamic marker to a
user's `.profile` (never hardcodes a parallel workspace path; no `.bashrc` edit, existing
profile content preserved); `vscode-settings` fills `python.defaultInterpreterPath` only when no
interpreter is already selected. Existing interpreter/project venv choices remain available.

The environment has a `python3` Jupyter kernelspec alias under its own `share/jupyter` only when
the base image actually has `ipykernel`; `jupyter=false` is recorded when absent. `JUPYTER_PATH`
and the kernel command both point to the same environment interpreter. The startup fragments in
`integration/` show how W3 can call this from the workspace startup and container-local code
server settings. No template or base image is edited here.

Local tests use a synthetic interpreter/pip fixture because this test host has no ensurepip/pip,
ipykernel, Jupyter client or GPUs; the fixture validates interpreter execution, pip identity,
preinstalled-package visibility, offline install arguments, and kernelspec entrypoint execution.
Real GPU/CUDA Torch, Jupyter protocol, actual base-image venv/ensurepip and template startup must
be verified in the CPU/T4 images by the coordinator. No real network, cluster, account or user
data is used.

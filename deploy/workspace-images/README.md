# Workspace images (R15F)

Facts corrected from the cached OCI: Debian 13.7 / Python 3.13, code-server at
`/opt/code-server/bin/code-server`, JupyterLab only from `jupyterlab.oci.tar`
(`/opt/jupyterlab`), base entrypoint `/usr/bin/tini -g -- /usr/local/bin/lab-workspace`,
no system node/npm, Node 22.20.0 tar available locally.

`cpu-dev/` is an **offline** recipe: `build.sh` fails unless the cached base OCI,
Node tar, JupyterLab tar and the complete npm tarball closure are present, then
runs `buildah bud --network none`. Missing closure = blocked, never an online npm
install. `verify.py` checks metadata/recipe invariants only; passing it is not proof
of a built image.

Status: **not built**. dsh 0.2.2-rc.1 requires Node >=24.9.0 (22.20.0 present) and
codex/claude npm tarballs are small wrappers whose platform payloads need their own
offline download; both are explicit blockers, not ready claims.

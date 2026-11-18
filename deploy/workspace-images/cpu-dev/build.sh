#!/bin/sh
# Offline cpu-dev build. Fails closed if any local artifact is missing.
set -eu
root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
vscode="${VSCODE_OCI:-/home/jay1an/coder/snapshot-2026-11-13/assets/coder-web-ide/vscode-web.oci.tar}"
jupyter="${JUPYTER_OCI:-/home/jay1an/coder/snapshot-2026-11-13/assets/coder-notebooks/jupyterlab.oci.tar}"
for f in "$vscode" "$jupyter" "$root/cpu-dev/offline/node/node-v24.22.3-linux-x64.tar.xz"; do
  [ -f "$f" ] || { echo "missing $f" >&2; exit 2; }
done
[ -x "$root/cpu-dev/offline/agents/bin/codex" ] || { echo "incomplete agents closure" >&2; exit 2; }
buildah pull oci-archive:"$vscode" >/dev/null
buildah tag "$(buildah images --format '{{.ID}}' | head -1)" lab.local/workspace-cpu-vscode-web:code-server-4.145.2
buildah pull oci-archive:"$jupyter" >/dev/null
buildah tag "$(buildah images --format '{{.ID}}' | head -1)" lab.local/workspace-jupyterlab:cache
exec buildah bud --network none --layers -t lab.local/cpu-dev:r15 "$root/cpu-dev"

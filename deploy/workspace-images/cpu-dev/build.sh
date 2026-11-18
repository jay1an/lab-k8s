#!/bin/sh
# Offline cpu-dev build. Fails closed when any local artifact is missing.
set -eu
root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
oci="${VSCODE_OCI:-/home/jay1an/coder/snapshot-2026-11-13/assets/coder-web-ide/vscode-web.oci.tar}"
[ -f "$oci" ] || { echo "missing cached VS Code OCI: $oci" >&2; exit 2; }
[ -f "$root/cpu-dev/offline/node-v22.20.0-linux-x64.tar.xz" ] || { echo "missing Node tar in offline/" >&2; exit 2; }
[ -d "$root/cpu-dev/offline/npm" ] || { echo "missing offline npm closure (run download plan first)" >&2; exit 2; }
[ -f "$root/cpu-dev/offline/jupyterlab.tar" ] || { echo "missing jupyterlab.tar (from jupyterlab.oci.tar /opt/jupyterlab)" >&2; exit 2; }
buildah pull oci-archive:"$oci" >/dev/null
buildah tag "$(buildah images --format '{{.ID}}' | head -1)" lab.local/workspace-cpu-vscode-web:cache 2>/dev/null || true
exec buildah bud --network none --layers -t lab.local/cpu-dev:r15 "$root/cpu-dev"

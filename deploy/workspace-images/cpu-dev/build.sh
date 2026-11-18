#!/bin/sh
# Offline cpu-dev build. Fails closed if any local artifact is missing.
set -eu
root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
vscode="${VSCODE_OCI:-/home/jay1an/coder/snapshot-2026-11-13/assets/coder-web-ide/vscode-web.oci.tar}"
jupyter="${JUPYTER_OCI:-/home/jay1an/coder/snapshot-2026-11-13/assets/coder-notebooks/jupyterlab.oci.tar}"
for f in "$vscode" "$jupyter" "$root/cpu-dev/offline/node/node-v24.22.3-linux-x64.tar.xz"; do
  [ -f "$f" ] || { echo "missing $f" >&2; exit 2; }
done
[ -x "$root/cpu-dev/offline/agents/node_modules/.bin/codex" ] || { echo "incomplete agents closure (node_modules/.bin/codex missing)" >&2; exit 2; }
vscode_id=$(buildah pull oci-archive:"$vscode")
buildah tag "$vscode_id" lab.local/workspace-cpu-vscode-web:code-server-4.145.2
jupyter_id=$(buildah pull oci-archive:"$jupyter")
buildah tag "$jupyter_id" lab.local/workspace-jupyterlab:cache
tag=${IMAGE_TAG:-lab.local/cpu-dev:r15k}
archive=${IMAGE_ARCHIVE:-/home/jay1an/coder/target-r15k/cpu-dev.oci.tar}
buildah bud --network none --layers -t "$tag" "$root/cpu-dev"
image_id=$(buildah images --format '{{.Name}}:{{.Tag}} {{.ID}}' | awk -v t="$tag" '$1==t{print $2; exit}')
mkdir -p "$(dirname "$archive")"
buildah push "$tag" "oci-archive:$archive"
echo "image_ref=$tag"
echo "image_id=$image_id"
echo "oci_archive=$archive"
echo "oci_sha256=$(sha256sum "$archive" | cut -d' ' -f1)"

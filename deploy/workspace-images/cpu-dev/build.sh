#!/bin/sh
# Offline cpu-dev build. Fails closed if any local artifact is missing.
set -eu
root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
vscode="${VSCODE_OCI:-/home/jay1an/coder/snapshot-2026-11-13/assets/coder-web-ide/vscode-web.oci.tar}"
jupyter="${JUPYTER_OCI:-/home/jay1an/coder/snapshot-2026-11-13/assets/coder-notebooks/jupyterlab.oci.tar}"
for f in "$vscode" "$jupyter" "$root/cpu-dev/offline/node/node-v24.22.3-linux-x64.tar.xz"; do
  [ -f "$f" ] || { echo "missing $f" >&2; exit 2; }
done
umask 077
parent=$(python3 -IB "$root/../../scripts/review/local/oci_output.py" --archive="${IMAGE_ARCHIVE:-}")
work=$(mktemp -d -- "$parent/cpu-dev.XXXXXXXXXX")
# Imports and intermediate tags are scoped to this archive. In particular a
# rebuild can never displace the pinned CPU base used by the GPU recipe.
b() { buildah --root "$work/store" --runroot "$work/run" --storage-driver overlay "$@"; }
cleanup() {
  if [ -d "$work/store" ] || [ -d "$work/run" ]; then
    b unshare rm --one-file-system -rf -- "$work"
  else
    rm -rf --one-file-system -- "$work"
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
export TMPDIR="$work"
archive="$work.oci.tar"
if [ -n "${IMAGE_ARCHIVE:-}" ]; then archive="$parent/${IMAGE_ARCHIVE##*/}"; fi

context="$root/cpu-dev"
if [ ! -e "$context/offline/agents" ] && [ ! -L "$context/offline/agents" ]; then
  python3 -IB "$context/restore_context.py" "$work"
  context="$work/context"
fi
for tool in codex claude dsh; do
  [ -x "$context/offline/agents/node_modules/.bin/$tool" ] || { echo "incomplete agents closure ($tool missing)" >&2; exit 2; }
done

loader="$root/../../scripts/review/local/oci_input.py"
vscode_id=$(python3 -IB "$loader" "$vscode")
b tag "$vscode_id" lab.local/workspace-cpu-vscode-web:code-server-4.145.2
jupyter_id=$(python3 -IB "$loader" "$jupyter")
b tag "$jupyter_id" lab.local/workspace-jupyterlab:cache
tag=${IMAGE_TAG:-lab.local/cpu-dev:offline}
# Keep COPY and the final read-only mode change in one output layer.
b bud --network none --pull=never --layers=false --force-rm --iidfile "$work/image.id" -t "$tag" "$context"
image_id=$(cat "$work/image.id")
[ -n "$image_id" ] || { echo "missing built image: $tag" >&2; exit 1; }
b push "$image_id" "oci-archive:$work/image.tar:$tag"
[ -s "$work/image.tar" ] && [ ! -L "$work/image.tar" ] || exit 1
chmod 0600 "$work/image.tar"
digest=$(sha256sum < "$work/image.tar")
# Atomic, no replacement even if another writer won the race.
ln -T -- "$work/image.tar" "$archive"
echo "image_ref=$tag"
echo "image_id=$image_id"
echo "oci_archive=$archive"
echo "oci_sha256=${digest%% *}"

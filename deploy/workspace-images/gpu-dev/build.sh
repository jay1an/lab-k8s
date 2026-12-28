#!/bin/sh
# Assemble an offline image from the two local, pinned bases on 01.
set -eu
[ "$#" -eq 1 ] || { echo "usage: $0 lab.local/gpu-dev:<new-version> | --restore-bases" >&2; exit 2; }
case "$1" in
  --restore-bases) ;;
  -*) echo "unsupported build option" >&2; exit 2 ;;
esac
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
STORE=${XDG_DATA_HOME:-$HOME/.local/share}/containers/storage
RUNROOT=$STORE-runroot
b() { buildah --root "$STORE" --runroot "$RUNROOT" "$@"; }
umask 077
parent=$(python3 -IB "$HERE/../../../scripts/review/local/oci_output.py" --shared-store "$STORE" --gpu-build)
WORK=$(mktemp -d -- "$parent/gpu-dev.XXXXXXXXXX")
trap 'rm -rf --one-file-system -- "$WORK"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
export TMPDIR="$WORK"

# Serialize tag lookup and publication across concurrent offline builds.
exec 9<"$STORE"
flock -n 9 || { echo "another GPU build is using this store" >&2; exit 1; }
b images --all --no-trunc --json > "$WORK/images.json"
python3 -IB "$HERE/../offline_inputs.py" "$1" < "$WORK/images.json"
if [ "$1" = --restore-bases ]; then exit 0; fi

# Only the two workspace commands belong in the context. The base layers
# remain in Buildah. No second copy of the CUDA tree is needed as a tarball.
context="$WORK/context"
mkdir "$context"
cp "$HERE/Dockerfile" "$HERE/../../workspace-observability-r31/workspace-status.py" \
  "$HERE/../../workspace-observability-r31/workspace-monitor.py" "$context/"
b bud --network none --pull=never --layers=false --force-rm --iidfile "$WORK/image.id" -t "$1" "$context"
test -s "$WORK/image.id"
echo "image_ref=$1"
echo "image_id=$(cat "$WORK/image.id")"

#!/bin/sh
# Run entrypoint checks inside the delivered image. No network except loopback.
set -eu
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
case $# in
  1|2) IMAGE=$1 ;;
  *) echo "usage: $0 <local-image> [ensure-dev.sh]" >&2; exit 2 ;;
esac
case "$IMAGE" in ''|-*) echo "choose an explicit local image" >&2; exit 2 ;; esac
TEMPLATE=${2:-$HERE/../../coder-pilot/workspace/scripts/ensure-dev.sh}
[ -f "$TEMPLATE" ] || { echo "missing template input: $TEMPLATE" >&2; exit 2; }
STORE=${XDG_DATA_HOME:-$HOME/.local/share}/containers/storage
RUNROOT=$STORE-runroot
b() { buildah --root "$STORE" --runroot "$RUNROOT" "$@"; }
umask 077
parent=$(python3 -IB "$HERE/../../../scripts/review/local/oci_output.py" --shared-store "$STORE")
WORK=$(mktemp -d -- "$parent/gpu-dev.XXXXXXXXXX")
export TMPDIR="$WORK"
C=
cleanup() {
  if [ -n "$C" ]; then b rm "$C" >/dev/null || echo "check build container $C" >&2; fi
  b unshare rm --one-file-system -rf -- "$WORK"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
C=$(b from --pull=never "$IMAGE")
passwd_file="$WORK/passwd"; group_file="$WORK/group"
printf 'u31011:x:31011:31011::/home/dev:/bin/bash\nu31012:x:31012:31012::/home/dev:/bin/bash\n' > "$passwd_file"
printf 'u31011:x:31011:\nu31012:x:31012:\n' > "$group_file"
# Use read-only copies so the smoke test works under a private build umask.
cp "$HERE/smoke-user.sh" "$WORK/smoke-user.sh"
cp "$TEMPLATE" "$WORK/ensure-dev.sh"
chmod 0644 "$passwd_file" "$group_file" "$WORK/smoke-user.sh" "$WORK/ensure-dev.sh"
for uid in 31011 31012; do
  home="$WORK/home-$uid"
  mkdir -p "$home"
  chmod 0777 "$home"
  b run --network none --user "$uid:$uid" \
    -v "$home:/home/dev:rw" \
    -v "$passwd_file:/tmp/nss-passwd:ro" \
    -v "$group_file:/tmp/nss-group:ro" \
    -v "$WORK/ensure-dev.sh:/tmp/ensure-dev.sh:ro" \
    -v "$WORK/smoke-user.sh:/tmp/smoke-user.sh:ro" \
    "$C" -- /bin/sh /tmp/smoke-user.sh "$uid"
done
b rm "$C" >/dev/null
C=
echo "smoke complete"

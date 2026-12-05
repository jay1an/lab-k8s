#!/bin/sh
set -eu
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cat > "$T/kubectl" <<'EOS'
#!/bin/sh
case "$*" in
  *"get node "*) printf '%s %s %s\n' "${NODE_ROLE:?}" "${NODE_GPU:?}" "${NODE_POOL:-}" ;;
  *"label node"*) echo "LABEL $*" >> "$WRITES" ;;
  *) exit 3 ;;
esac
EOS
chmod +x "$T/kubectl"
try() {
  role=$1; gpu=$2; pool=$3; expect=$4
  : > "$T/writes"
  set +e
  KUBECTL="$T/kubectl" WRITES="$T/writes" NODE_ROLE="$role" NODE_GPU="$gpu" NODE_POOL="$pool" \
    "$HERE/../cluster/apply_gpu_pool_labels.sh" --execute >/dev/null 2>&1
  rc=$?
  set -e
  [ "$rc" = "$expect" ] || { echo "role=$role gpu=$gpu pool=$pool rc=$rc want $expect" >&2; exit 1; }
}
try compute Tesla-T4 "" 0
try compute Tesla-T4 "<none>" 0
test -s "$T/writes" || { echo "pool label not written" >&2; exit 1; }
try compute A100 "" 2
try control Tesla-T4 "" 2
try compute Tesla-T4 other 2
echo "gpu pool label script OK: role/gpu checked, conflict stopped, only pool written"

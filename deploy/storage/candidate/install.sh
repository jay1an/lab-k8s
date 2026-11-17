#!/bin/sh
# Install the storage executor/runner on the control node. Plan by default.
#   sh install.sh --source <checkout> --helper <quota-helper> [--ref <git-ref>] [--execute]
set -eu
source=""; helper=""; ref="$(date +%Y%m%dT%H%M%S)"; execute=0; dest=/opt/lab-storage; units=1
while [ $# -gt 0 ]; do case "$1" in
  --source) source=$2; shift 2;; --helper) helper=$2; shift 2;;
  --ref) ref=$2; shift 2;; --execute) execute=1; shift;;
  --dest) dest=$2; shift 2;; --no-units) units=0; shift;;
  *) echo "unknown argument: $1" >&2; exit 2;; esac; done
[ -n "$source" ] && [ -d "$source/services/lab-storage" ] || { echo "--source must be a checkout" >&2; exit 2; }
[ -n "$helper" ] && [ -f "$helper" ] || { echo "--helper must exist" >&2; exit 2; }
release="$dest/releases/$ref"
echo "release: $release"
echo "current: $dest/releases/current -> $release"
echo "config:  /etc/lab-storage/executor.json (0600, installed only if absent)"
echo "units:   lab-storage-executor, lab-storage-internal-tunnel, lab-storage-runner"
if [ "$execute" -ne 1 ]; then
  echo "plan only: re-run with --execute as root"; exit 0
fi
if [ "$dest" = /opt/lab-storage ] && [ "$(id -u)" -ne 0 ]; then echo "--execute into /opt requires root" >&2; exit 1; fi
[ ! -e "$release" ] || { echo "release already exists: $release" >&2; exit 1; }
install -d -m 0700 "$dest/releases"
install -d -m 0755 "$release"
cp -a "$source/services/lab-storage/lab_storage" "$release/lab_storage"
cp "$source/services/lab-storage/lab-storagectl" "$release/lab-storagectl.py"
install -d -m 0755 "$release/scripts"
cp -a "$source/scripts/storage" "$release/scripts/storage"
install -m 0755 "$helper" "$release/quota-helper"
cat > "$release/lab-storagectl" <<'WRAPPER'
#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export LAB_STORAGE_REPO="$ROOT"
exec python3 "$ROOT/lab-storagectl.py" "$@"
WRAPPER
chmod 0755 "$release/lab-storagectl" "$release/quota-helper"
ln -sfn "$release" "$dest/releases/current"
if [ "$units" -eq 1 ]; then
  install -d -m 0700 /etc/lab-storage
  [ -e /etc/lab-storage/executor.json ] || install -m 0600 "$(dirname "$0")/executor.json" /etc/lab-storage/executor.json
  for unit in lab-storage-executor lab-storage-internal-tunnel lab-storage-runner; do
    install -m 0644 "$(dirname "$0")/$unit.service" /etc/systemd/system/$unit.service
  done
  systemctl daemon-reload
fi
echo "installed; provide /etc/lab-storage/{kubeconfig,token,runner-token} then:"
echo "  systemctl enable --now lab-storage-internal-tunnel lab-storage-executor lab-storage-runner"

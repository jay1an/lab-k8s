#!/bin/sh
# Install the storage executor/runner on the control node. Plan by default.
#   sh install.sh --source <checkout> --helper <quota-helper> [--ref <git-ref>] [--execute]
set -eu
source=""; helper=""; ref="$(date +%Y%m%dT%H%M%S)"; execute=0
while [ $# -gt 0 ]; do case "$1" in
  --source) source=$2; shift 2;; --helper) helper=$2; shift 2;;
  --ref) ref=$2; shift 2;; --execute) execute=1; shift;;
  *) echo "unknown argument: $1" >&2; exit 2;; esac; done
[ -n "$source" ] && [ -d "$source/services/lab-storage" ] || { echo "--source must be a checkout" >&2; exit 2; }
[ -n "$helper" ] && [ -f "$helper" ] || { echo "--helper must exist" >&2; exit 2; }
release=/opt/lab-storage/releases/"$ref"
echo "release: $release"
echo "current: /opt/lab-storage/current -> $release"
echo "config:  /etc/lab-storage/executor.json (0600, installed only if absent)"
echo "units:   lab-storage-executor, lab-storage-internal-tunnel, lab-storage-runner"
if [ "$execute" -ne 1 ]; then
  echo "plan only: re-run with --execute as root"; exit 0
fi
[ "$(id -u)" -eq 0 ] || { echo "--execute requires root" >&2; exit 1; }
[ ! -e "$release" ] || { echo "release already exists: $release" >&2; exit 1; }
install -d -m 0700 /opt/lab-storage/releases
install -d -m 0755 "$release"
cp -a "$source/services/lab-storage/." "$release/"
cp -a "$source/scripts/storage" "$release/scripts-storage"
cp "$source/services/lab-storage/lab-storagectl" "$release/lab-storagectl"
install -m 0755 "$helper" "$release/quota-helper"
chmod 0755 "$release/lab-storagectl" "$release/quota-helper"
ln -sfn "$release" /opt/lab-storage/current
install -d -m 0700 /etc/lab-storage
[ -e /etc/lab-storage/executor.json ] || install -m 0600 "$(dirname "$0")/executor.json" /etc/lab-storage/executor.json
for unit in lab-storage-executor lab-storage-internal-tunnel lab-storage-runner; do
  install -m 0644 "$(dirname "$0")/$unit.service" /etc/systemd/system/$unit.service
done
systemctl daemon-reload
echo "installed; provide /etc/lab-storage/{kubeconfig,token,runner-token} then:"
echo "  systemctl enable --now lab-storage-internal-tunnel lab-storage-executor lab-storage-runner"

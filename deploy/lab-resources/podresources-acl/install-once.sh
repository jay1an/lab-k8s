#!/bin/sh
# One-shot install and apply; no systemd path/service listener.
set -eu
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
GID=63001
GROUP=lab-gpu-collector
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
command -v setfacl >/dev/null || { echo "missing acl package; install acl first" >&2; exit 2; }
if ! getent group "$GROUP" >/dev/null; then
  groupadd --system --gid "$GID" "$GROUP"
elif [ "$(getent group "$GROUP" | cut -d: -f3)" != "$GID" ]; then
  echo "existing $GROUP has a different GID" >&2; exit 3
fi
install -m 0755 "$HERE/podresources-acl.py" /usr/local/sbin/podresources-acl
/usr/local/sbin/podresources-acl check --gid "$GID" || true
/usr/local/sbin/podresources-acl apply --gid "$GID"
/usr/local/sbin/podresources-acl check --gid "$GID"
echo "one-shot ACL applied; re-run apply after kubelet recreates the socket"

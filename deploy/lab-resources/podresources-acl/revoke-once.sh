#!/bin/sh
# One-shot revoke; removes only GID 63001 ACL entries. No service changes.
set -eu
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
/usr/local/sbin/podresources-acl revoke --gid 63001
/usr/local/sbin/podresources-acl check --gid 63001 || true
echo "one-shot ACL revoked; group may remain"

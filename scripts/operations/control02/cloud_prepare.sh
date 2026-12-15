#!/bin/bash
# Launch as jay1an on 01. All target checks are read-only.
set -eu
cd "$(dirname "$0")"
test "$(hostname -s)" = lab-control-01
test "$(id -un)" = jay1an
if ! ssh -T -o StrictHostKeyChecking=yes -o ConnectTimeout=10 jay1an@192.168.1.206 'bash -se' <<'REMOTE'
test "$(hostname -s)" = lab-control-02
test "$(cat /etc/machine-id)" = 06ad7c7d67d14b999bf0a196f0142435
echo '02 host identity verified'
for tool in docker docker-compose containerd ctr nerdctl tailscale mount.nfs caddy; do
    command -v "$tool" || echo "$tool absent from PATH"
done
for unit in docker containerd tailscaled lab-portal-gateway; do
    echo "$unit $(systemctl is-active "$unit" || true)"
done
dpkg-query -W -f='${Package} ${Version}\n' containerd containerd.io docker.io docker-ce docker-compose-plugin nfs-common 2>/dev/null || true
df -h / /data
findmnt -rn -t nfs,nfs4 -o TARGET,FSTYPE | grep -E '^/mnt/nas(/| )' || echo 'No /mnt/nas NFS mount'
ss -Hltun | awk '$5 ~ /:(80|443|8080|8443|41641)$/ {print "occupied", $1,$5}'
for host in coder.lab.apple1ab.site idp.lab.apple1ab.site cloud.lab.apple1ab.site; do
    curl --noproxy '*' --max-time 8 -sS -o /dev/null -w "$host %{remote_ip} HTTP %{http_code}\n" "https://$host/" || true
done
REMOTE
then
    echo '02 inspection incomplete. Continuing local file check.'
fi
sudo /usr/bin/python3 -IB cloud_files.py

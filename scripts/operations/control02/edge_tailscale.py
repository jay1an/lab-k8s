"""Install the same verified client on 02. Do not enroll, publish routes or copy state."""
import hashlib
from pathlib import Path
import subprocess
import sys

digest='12f8cf7b1da6537686f8c0019878d1b912c064e3974d22c6826dde3534bfa8d3'
package=Path('/var/cache/apt/archives/tailscale_1.106.4_amd64.deb')
script="""set -eu
test "$(hostname -s)" = lab-control-02
test "$(cat /etc/machine-id)" = 06ad7c7d67d14b999bf0a196f0142435
test -c /dev/net/tun
test ! -e /var/lib/tailscale/tailscaled.state
test ! -e /usr/sbin/tailscaled
umask 077
dir=$(mktemp -d /var/tmp/lab-tailscale.XXXXXXXX)
trap 'rm -f "$dir/client.deb"; rmdir "$dir"' EXIT
cat >"$dir/client.deb"
echo 'DIGEST  '"$dir/client.deb" | sha256sum -c -
test "$(dpkg-deb -f "$dir/client.deb" Package)" = tailscale
test "$(dpkg-deb -f "$dir/client.deb" Version)" = 1.106.4
test "$(dpkg-deb -f "$dir/client.deb" Architecture)" = amd64
dpkg --no-act -i "$dir/client.deb"
dpkg -i "$dir/client.deb"
systemctl disable --now tailscaled.service
tailscale version | head -1
test "$(systemctl is-active tailscaled.service)" = inactive
curl -fsS --max-time 10 --noproxy '*' -o /dev/null https://47.108.198.164/health
echo 'PASS 02 client installed, inactive. Headscale TLS OK. No routes changed.'
""".replace('DIGEST',digest)


if __name__=='__main__':
    import shlex
    if len(sys.argv)!=3 or sys.argv[1]!='--install':
        raise SystemExit('usage: edge_tailscale.py --install SSH_CONTROL_SOCKET')
    meta=subprocess.check_output(['apt-cache','show','tailscale=1.106.4'],text=True)
    with package.open('rb') as f:
        if 'SHA256: '+digest not in meta.splitlines() or hashlib.file_digest(f,'sha256').hexdigest()!=digest:
            raise SystemExit('package mismatch')
        f.seek(0)
        subprocess.run(['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-S',sys.argv[2],
                        'jay1an@192.168.1.206','sudo -n /bin/sh -c '+shlex.quote(script)],stdin=f,check=True)

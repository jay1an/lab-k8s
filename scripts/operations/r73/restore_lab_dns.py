"""Recover the IPv4 lab resolver only for the observed missing IPv6 listener."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess


V6 = 'fd00:f8c9:38d:5bd9:7eb6:11ff:fe15:af06'
LOCAL = '192.168.1.205'
EDGE = '192.168.1.206'
EXTRA = Path('/etc/dnsmasq.d/99-lab-ipv6.conf')
SAVED = Path('/etc/lab-net/99-lab-ipv6.conf.before-recovery')
SYSTEMCTL = '/usr/bin/systemctl'


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def run(*args):
    return subprocess.check_output(args, text=True, timeout=25).strip()


def addresses():
    return {addr['local'] for iface in json.loads(run('/usr/sbin/ip', '-j', 'addr'))
            for addr in iface.get('addr_info', [])}


def check_zone():
    for subdomain in ('coder', 'idp', 'cloud', 'check.apps'):
        answers = run('/usr/bin/dig', '+time=2', '+tries=1', '+short', '@' + LOCAL,
                      subdomain + '.lab.apple1ab.site', 'A')
        require(answers.split() == [EDGE], 'Unexpected DNS answer for ' + subdomain)
    print('PASS lab DNS for portal, login, Cloud and apps')


def start_without_listener():
    run('/usr/sbin/dnsmasq', '--test')
    os.link(EXTRA, SAVED, follow_symlinks=False)  # refuse to replace a backup
    try:
        EXTRA.unlink()
        run('/usr/sbin/dnsmasq', '--test')
        run(SYSTEMCTL, 'start', 'dnsmasq.service')
    except BaseException:
        if not os.path.lexists(EXTRA):
            os.link(SAVED, EXTRA, follow_symlinks=False)
        if EXTRA.samefile(SAVED):
            SAVED.unlink()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    require(socket.gethostname() == 'lab-control-01' and LOCAL in addresses(), 'Unexpected host')
    state = run(SYSTEMCTL, 'show', 'dnsmasq.service', '-p', 'ActiveState', '--value')
    if state == 'active':
        check_zone()
        return
    require(state == 'failed', 'Service is not in the expected failed state')
    require(EXTRA.resolve() == EXTRA and EXTRA.is_file() and EXTRA.stat().st_uid == 0
            and not EXTRA.stat().st_mode & 0o022 and EXTRA.read_text().strip() == 'listen-address=' + V6,
            'Unexpected listener file')
    require(V6 not in addresses(), 'IPv6 address is back, check the service before changing anything')
    print('DNS failed, configured IPv6 listener absent. Preserve its configuration in', SAVED)
    if not args.apply:
        return
    require(os.geteuid() == 0, 'Requires local administrator privileges')
    require(SAVED.parent.resolve() == SAVED.parent and SAVED.parent.stat().st_uid == 0
            and not SAVED.parent.stat().st_mode & 0o022, 'Unexpected backup directory')
    start_without_listener()
    check_zone()
    run('/usr/bin/resolvectl', 'flush-caches')
    print('PASS IPv4 DNS recovered. The previous IPv6 listener remains saved.')


if __name__ == '__main__':
    main()

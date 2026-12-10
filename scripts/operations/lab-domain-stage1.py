#!/usr/bin/env python3
"""Install the reviewed lab certificate and inventory the live gateway."""

import argparse
import fcntl
import grp
import json
import os
from pathlib import Path
import pwd
import shutil
import stat
import subprocess
import sys
import tempfile


GATEWAY = Path('/etc/lab-portal')
RELEASES = Path('/opt/lab-portal/releases')
SOURCE = Path('/home/jay1an/lab-cert')
GATEWAY_USER = 'lab-portal-gateway'
HOSTS = ('coder.lab.apple1ab.site', 'idp.lab.apple1ab.site', 'check.apps.lab.apple1ab.site')


def run(*args):
    result = subprocess.run(args, check=False, capture_output=True, timeout=15)
    if result.returncode:
        raise RuntimeError(f'{Path(args[0]).name} exited with {result.returncode}')
    return result.stdout


def inspect_source():
    cert, key = SOURCE / 'lab.crt', SOURCE / 'lab.key'
    source_uid = pwd.getpwnam('jay1an').pw_uid
    for path in (cert, key):
        meta = path.lstat()
        if not stat.S_ISREG(meta.st_mode) or meta.st_uid != source_uid:
            raise ValueError(f'{path.name} must be a regular file belonging to jay1an')
    if key.stat().st_mode & 0o077:
        raise ValueError('The source key must be private to its owner')
    for host in HOSTS:
        run('openssl', 'verify', '-CApath', '/etc/ssl/certs', '-untrusted', str(cert),
            '-verify_hostname', host, str(cert))
    public_key = run('openssl', 'x509', '-in', str(cert), '-noout', '-pubkey')
    if public_key != run('openssl', 'pkey', '-in', str(key), '-pubout', '-passin', 'pass:'):
        raise ValueError('Certificate and key do not match')
    expiry = run('openssl', 'x509', '-in', str(cert), '-noout', '-enddate').decode().strip()
    return cert, key, expiry.removeprefix('notAfter=')


def route_hosts(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == 'host' and isinstance(value, list):
                yield value
            else:
                yield from route_hosts(value)
    elif isinstance(node, list):
        for item in node:
            yield from route_hosts(item)


def inventory(release):
    cfg = json.loads((release / 'caddy.json').read_text())
    host_matches = list(route_hosts(cfg.get('apps', {}).get('http', {})))
    tls = cfg.get('apps', {}).get('tls', {}).get('certificates', {}).get('load_files', [])
    exe_paths = (SOURCE.parent / '.acme.sh/acme.sh', Path('/root/.acme.sh/acme.sh'))
    acme_paths = [str(path) for path in exe_paths if path.is_file()]
    if shutil.which('acme.sh'):
        acme_paths.append(shutil.which('acme.sh'))
    primary = HOSTS[0]
    renewal_profiles = [str(path) for home in (SOURCE.parent, Path('/root'))
                        for name in (primary, f'{primary}_ecc')
                        if (path := home / '.acme.sh' / name / f'{primary}.conf').is_file()]
    return {
        'active_release': str(release),
        'host_match_count': len(host_matches),
        'configured_hosts': sorted({host for match in host_matches for host in match}),
        'active_certificate_paths': [entry.get('certificate') for entry in tls],
        'acme_executables': acme_paths,
        'matching_acme_profiles': renewal_profiles,
    }


def install(source, target, mode, gid):
    if target.exists() or target.is_symlink():
        meta = target.lstat()
        if (stat.S_ISREG(meta.st_mode) and meta.st_uid == 0 and meta.st_gid == gid
                and stat.S_IMODE(meta.st_mode) == mode and target.read_bytes() == source.read_bytes()):
            return
        raise ValueError(f'Refusing to overwrite {target.name}')
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix='.stage1-', delete=False) as file:
        staged = Path(file.name)
        try:
            with source.open('rb') as incoming:
                shutil.copyfileobj(incoming, file)
            file.flush()
            os.fsync(file.fileno())
            os.fchown(file.fileno(), 0, gid)
            os.fchmod(file.fileno(), mode)
            os.link(staged, target)
        finally:
            staged.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    cert, key, expiry = inspect_source()
    if not args.execute:
        print(json.dumps({'certificate_verified': True, 'key_matches': True, 'expires': expiry}))
        return
    if os.geteuid() != 0:
        raise ValueError('Run --execute with sudo in the control node terminal')
    with Path('/run/lock/lab-candidate-a1.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        release = GATEWAY.resolve(strict=True)
        if release.parent != RELEASES or release.stat().st_uid != 0:
            raise ValueError('Unexpected active gateway release')
        facts = inventory(release)
        gid = grp.getgrnam(GATEWAY_USER).gr_gid
        directory = release / 'certs'
        if not directory.exists():
            directory.mkdir(mode=0o750)
            os.chown(directory, 0, gid)
        if directory.is_symlink() or not directory.is_dir() or directory.stat().st_uid != 0:
            raise ValueError('Unexpected certificate directory')
        destination_cert = directory / 'lab-apple1ab-fullchain.pem'
        destination_key = directory / 'lab-apple1ab-key.pem'
        install(cert, destination_cert, 0o644, gid)
        install(key, destination_key, 0o640, gid)
        for path in (destination_cert, destination_key):
            run('runuser', '-u', GATEWAY_USER, '--', '/usr/bin/test', '-r', str(path))
        facts.update(certificate_installed=True, expires=expiry,
                     certificate_path=str(GATEWAY / 'certs' / destination_cert.name),
                     gateway_restarted=False)
        print(json.dumps(facts, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f'Certificate stage stopped: {exc}')

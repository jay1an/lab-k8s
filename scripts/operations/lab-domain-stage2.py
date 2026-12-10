#!/usr/bin/env python3
"""Stage and activate the new HTTPS virtual hosts after certificate install."""

import argparse
from contextlib import closing
import copy
import fcntl
import grp
import http.client
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import time


CURRENT = Path('/etc/lab-portal')
RELEASES = Path('/opt/lab-portal/releases')
DESTINATION = RELEASES / 'lab-public-domain-20261210'
UNIT = 'lab-portal-gateway.service'
ADDRESS = '192.168.1.205'
MAP = {
    'coder-candidate.lab.internal': 'coder.lab.apple1ab.site',
    'idp-candidate.lab.internal': 'idp.lab.apple1ab.site',
    '*.apps.coder-candidate.lab.internal': '*.apps.lab.apple1ab.site',
}
CERT = CURRENT / 'certs/lab-apple1ab-fullchain.pem'
KEY = CURRENT / 'certs/lab-apple1ab-key.pem'
REPO = Path(__file__).resolve().parents[2]
OLD_CA = REPO / 'docs/coordination/executed/A1/candidate-ca.crt'


def run(*args):
    result = subprocess.run(args, capture_output=True, timeout=35)
    if result.returncode:
        raise RuntimeError(f'{Path(args[0]).name} exited with {result.returncode}')


def extend_matches(node, counts, key_name=''):
    if isinstance(node, dict):
        for key, value in node.items():
            extend_matches(value, counts, key)
    elif isinstance(node, list):
        if key_name in ('host', 'sni'):
            for host in list(node):
                if isinstance(host, str) and host in MAP:
                    counts[host] += 1
                    if MAP[host] not in node:
                        node.append(MAP[host])
        else:
            for item in node:
                extend_matches(item, counts)


def old_literals(node, path=()):
    if isinstance(node, dict):
        for key, value in node.items():
            if key not in ('host', 'sni', 'default_sni'):
                yield from old_literals(value, (*path, key))
    elif isinstance(node, list):
        for index, item in enumerate(node):
            yield from old_literals(item, (*path, str(index)))
    elif isinstance(node, str):
        for old in MAP:
            if re.search(r'(?<![a-zA-Z0-9.-])' + re.escape(old) + r'(?![a-zA-Z0-9.-])', node):
                yield '.'.join(path)
                break


def render(original):
    config = copy.deepcopy(original)
    http = config['apps']['http']
    if not any(ADDRESS + ':443' in server.get('listen', []) for server in http['servers'].values()):
        raise ValueError('Expected lab HTTPS listener is absent')
    embedded = sorted(set(old_literals(http)))
    if embedded:
        raise ValueError('Existing gateway has embedded old hosts at ' + ', '.join(embedded))
    counts = dict.fromkeys(MAP, 0)
    extend_matches(http, counts)
    if not all(counts.values()):
        raise ValueError('Missing an expected source host match')
    certificates = config['apps']['tls']['certificates']['load_files']
    entry = {'certificate': str(CERT), 'key': str(KEY)}
    if entry not in certificates:
        certificates.append(entry)
    return config, counts


def switch_release(release):
    with tempfile.TemporaryDirectory(dir=CURRENT.parent, prefix='.lab-domain-switch-') as directory:
        link = Path(directory) / 'gateway'
        link.symlink_to(release)
        link.replace(CURRENT)


class GatewayConnection(http.client.HTTPSConnection):
    def connect(self):
        raw = socket.create_connection((ADDRESS, 443), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def response_status(host, path, context):
    with closing(GatewayConnection(host, timeout=5, context=context)) as conn:
        conn.request('GET', path)
        response = conn.getresponse()
        return response.status


def verify():
    public = ssl.create_default_context()
    private = ssl.create_default_context(cafile=str(OLD_CA))
    status = {
        'new_portal': response_status(MAP['coder-candidate.lab.internal'], '/lab/', public),
        'new_oidc_discovery': response_status(MAP['idp-candidate.lab.internal'],
            '/realms/lab-candidate/.well-known/openid-configuration', public),
        'new_app_wildcard': response_status('check.apps.lab.apple1ab.site', '/', public),
        'current_portal': response_status('coder-candidate.lab.internal', '/lab/', private),
    }
    if not all(status[k] == 200 for k in ('new_portal', 'new_oidc_discovery', 'current_portal')):
        raise RuntimeError('HTTPS route health check failed: ' + str(status))
    return status


def stage(base, config):
    gid = grp.getgrnam('lab-portal-gateway').gr_gid
    if DESTINATION.exists():
        if DESTINATION.is_symlink() or DESTINATION.stat().st_uid != 0:
            raise ValueError('Existing gateway stage directory is unexpected')
        if json.loads((DESTINATION / 'caddy.json').read_text()) != config:
            raise ValueError('Existing stage configuration differs')
        return
    with tempfile.TemporaryDirectory(prefix='.lab-domain-stage-', dir=RELEASES) as directory:
        staged = Path(directory) / 'release'
        staged.mkdir(mode=0o750)
        os.chown(staged, 0, gid)
        for child in base.iterdir():
            if child.name != 'caddy.json':
                (staged / child.name).symlink_to(child)
        cfg = staged / 'caddy.json'
        cfg.write_text(json.dumps(config, indent=2) + '\n')
        os.chown(cfg, 0, gid)
        cfg.chmod(0o640)
        run(str(base / 'caddy'), 'validate', '--config', str(cfg))
        staged.rename(DESTINATION)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise ValueError('The gateway configuration requires sudo in the control node terminal')
    with Path('/run/lock/lab-candidate-a1.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        base = CURRENT.resolve(strict=True)
        if base.parent != RELEASES or base.stat().st_uid != 0:
            raise ValueError('Unexpected active gateway release')
        if not CERT.is_file() or not KEY.is_file():
            raise ValueError('Install the new certificate and key first')
        if base == DESTINATION:
            print(json.dumps({'active': str(base), 'routes': verify()}))
            return
        config, counts = render(json.loads((base / 'caddy.json').read_text()))
        if not args.execute:
            print(json.dumps({'source': str(base), 'matching_rules': counts, 'destination': str(DESTINATION)}))
            return
        stage(base, config)
        try:
            switch_release(DESTINATION)
            run('systemctl', 'restart', UNIT)
            last = None
            for _ in range(4):
                try:
                    status = verify()
                    break
                except (OSError, RuntimeError, http.client.HTTPException) as exc:
                    last = exc
                    time.sleep(1)
            else:
                raise RuntimeError(f'Staged gateway was unhealthy: {last}')
        except BaseException:
            switch_release(base)
            run('systemctl', 'restart', UNIT)
            raise
        print(json.dumps({'active': str(DESTINATION), 'previous': str(base),
                          'matching_rules': counts, 'routes': status}, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f'Gateway stage stopped: {exc}')

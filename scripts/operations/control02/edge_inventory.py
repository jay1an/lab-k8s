"""Read-only migration inventory on 01. Never print env, credentials, config or file lists."""
import json
import os
from pathlib import Path
import re
import socket
import subprocess


def run(*cmd):
    return subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL,
                                   timeout=25).strip()


def upstreams(obj):
    if isinstance(obj, list):
        for item in obj:
            yield from upstreams(item)
    elif isinstance(obj, dict):
        addr = obj.get('dial')
        if isinstance(addr, str):
            yield addr if re.fullmatch(r'[0-9.]+:[0-9]+', addr) else 'non-IP'
        yield from upstreams(list(obj.values()))


def inventory():
    if os.geteuid() or socket.gethostname().split('.')[0] != 'lab-control-01':
        raise SystemExit('Run with sudo on lab-control-01')
    gateway = json.loads(Path('/etc/lab-portal/caddy.json').read_text())
    print('Gateway upstreams', sorted(set(upstreams(gateway))))
    print('Compose present', Path('/opt/research-archive/docker-compose.yml').is_file())
    docker = '/usr/bin/docker'
    ids = run(docker, 'ps', '-aq', '--filter',
              'label=com.docker.compose.project=research-archive').split()
    if not ids:
        raise SystemExit('Archive Compose containers missing')
    for item in json.loads(run(docker, 'inspect', *ids)):
        image = item['Config']['Image']
        name = item['Name'].lstrip('/')
        print(name, image, item['State']['Status'], 'networks',
              len(item['NetworkSettings']['Networks']))
        for mount in item['Mounts']:
            print(' ', mount['Type'], mount['Destination'], 'rw', mount['RW'],
                  'NAS', os.path.realpath(mount['Source']).startswith('/mnt/nas/'))
        if re.match(r'^(?:.*/)?postgres[:@]', image) and item['State']['Running']:
            sql = ('SELECT current_setting(\'server_version_num\')::int, '
                   'pg_database_size(current_database())')
            result = run(docker, 'exec', name, 'sh', '-ec',
                         'exec psql -XAtw -U "${POSTGRES_USER:-postgres}" '
                         '-d "${POSTGRES_DB:-${POSTGRES_USER:-postgres}}" -c "$1"', 'check', sql)
            if not re.fullmatch(r'[0-9]+[|][0-9]+', result):
                raise SystemExit('Unexpected database response')
            print('  PG version number | bytes', result)
    for unit in ['lab-library-r45'] + ['research-archive-' + job for job in
                                       ('watch', 'backup', 'verify', 'security')]:
        print(unit, run('systemctl', 'show', unit+'.timer', '-p', 'ActiveState', '--value'),
              run('systemctl', 'show', unit+'.service', '-p', 'Result',
                  '-p', 'ExecMainExitTimestamp', '--value').replace('\n', ' '))
    print('Inventory complete. No changes.')


if __name__ == '__main__':
    try:
        inventory()
    except Exception as exc:
        raise SystemExit('Inventory incomplete: '+type(exc).__name__) from None

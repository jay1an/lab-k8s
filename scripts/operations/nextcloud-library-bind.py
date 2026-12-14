"""Operator stage: add only read-only NAS binds to ra-app. No user grants or publishing."""
import argparse
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import time

import yaml

access = runpy.run_path(str(Path(__file__).with_name('nextcloud-access.py')))
link = access['link']
run, check, compose = link['run'], link['check'], link['COMPOSE']
names = ('datasets', 'models')
project = 'research-archive'


def source(name):
    p = Path('/mnt/nas') / name
    check(p.resolve() == p and p.is_dir() and p.stat().st_uid == 99, 'NAS directory changed')
    check(run('findmnt', '-n', '-T', str(p), '-o', 'SOURCE,FSTYPE').split()
          == ['192.168.1.201:/nas', 'nfs4'], 'Unexpected NFS source')
    return str(p)


def render(text):
    expected = yaml.safe_load(text)
    volumes = expected['services']['app']['volumes']
    check(isinstance(volumes, list) and volumes, 'Expected app volumes list')
    node = yaml.compose(text)
    for key in ('services', 'app', 'volumes'):
        node, = [v for k, v in node.value if k.value == key]
    check(not node.flow_style, 'Expected block volumes')
    at = node.start_mark.index
    indent = ' ' * node.start_mark.column
    entries = [dict(type='bind', source='/mnt/nas/'+n, target='/'+n, read_only=True,
                    bind={'create_host_path': False}) for n in names]
    volumes[:0] = entries
    insert = ''.join('- '+json.dumps(item)+'\n'+indent for item in entries)
    candidate = text[:at]+insert+text[at:]
    check(yaml.safe_load(candidate) == expected, 'Unexpected YAML change')
    return candidate


def docker_compose(path):
    return ['docker', 'compose', '--project-directory', str(compose.parent),
            '-p', project, '-f', str(path)]


def resolved(path):
    return json.loads(run(*docker_compose(path), 'config', '--format', 'json'))


def verify_delta(before, after):
    rest = copy.deepcopy(after)
    volumes = rest['services']['app']['volumes']
    for name in names:
        item, = [v for v in volumes if v['target'] == '/'+name]
        check(item['type'] == 'bind' and item['source'] == '/mnt/nas/'+name
              and item.get('read_only') is True and not item.get('bind', {}).get('create_host_path'),
              'Expected read-only NAS bind')
        volumes.remove(item)
    check(rest == before, 'Other Compose settings would change')


def mounts():
    rows = json.loads(run('docker', 'inspect', '-f', '{{json .Mounts}}', 'ra-app'))
    return {m['Destination']: (m['Type'], m['Source'], m['RW']) for m in rows}


def identity():
    fmt = '{{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}} {{index .Config.Labels "com.docker.compose.project.config_files"}}'
    check(run('docker', 'inspect', '-f', fmt, 'ra-app') == project+' app '+str(compose),
          'Unexpected ra-app project')
    return run('docker', 'inspect', '-f', '{{.Image}}', 'ra-app')


def baseline():
    status = access['read']('status')
    check(status['installed'] and not status['maintenance'] and not status['needsDbUpgrade'],
          'Nextcloud unavailable or requires upgrade')
    check(access['occ']('config:system:get', 'datadirectory') == '/archive-store/nextcloud-data',
          'Unexpected storage path')
    scopes = access['read']('files_external:list')
    check(not any(m['mount_point'].strip('/') in names for m in scopes), 'Already exposed by Nextcloud')
    groups = access['read']('group:list', '--limit=1000')
    for role in ('students', 'teachers'):
        gid = hashlib.sha256(('1_0_/lab-'+role).encode()).hexdigest()
        check(bool(groups.get(gid)), 'Missing OIDC group '+role)
        print('Mapped', role, 'members', len(groups[gid]))
    return status['versionstring'], scopes


def restart(expected, image, initial, discovery):
    cmd = docker_compose(compose)+['up','-d','--no-deps','--no-build','--pull','never','--force-recreate','app']
    result = subprocess.run(cmd, capture_output=True, timeout=180)
    check(result.returncode == 0, 'Compose app recreation failed')
    check(identity() == image and mounts() == expected, 'Image or mount mismatch')
    for attempt in range(45):
        try:
            if baseline() == initial:
                break
        except RuntimeError:
            pass
        time.sleep(2)
    else:
        raise RuntimeError('Nextcloud did not return to baseline')
    run('docker','exec','ra-web','nginx','-t')
    run('docker','exec','ra-web','nginx','-s','reload')
    time.sleep(2)
    check(link['probe']('normal') == discovery, 'IdP source or health changed')
    access['verify_access']()


def check_dirs():
    for name in names:
        source(name)
        run('docker','exec','-u','99','ra-app','sh','-ec',
            'test -d "$1" && test -r "$1" && test -x "$1" && ! test -w "$1"', 'sh','/'+name)


def main(apply):
    check(os.geteuid() == 0, 'Run on the control node as root')
    check(compose.is_file() and not compose.is_symlink() and compose.stat().st_uid == 0
          and not compose.stat().st_mode & 0o022, 'Unexpected Compose file ownership')
    image = identity()
    old = compose.read_bytes()
    prior = mounts()
    added = {'/'+name: ('bind', source(name), False) for name in names}
    check(prior['/archive-ro'][2] is False and prior['/archive-store'][2] is True
          and prior['/var/www/html'][0] == 'volume', 'Archive baseline changed')
    check(all(Path(m[1]) != Path('/mnt/nas') for m in prior.values()), 'Unexpected NAS root bind')
    before = resolved(compose)
    app = before['services']['app']
    check(run('docker','image','inspect','-f','{{.Id}}',app['image']) == image, 'Local image drift')
    initial = baseline()
    discovery = link['probe']('normal')
    check(discovery[:2] == [0,200] and discovery[3], 'IdP preflight failed')
    access['verify_access']()
    if set(added) & set(prior):
        check(added.items() <= prior.items(), 'Partial or writable library binds')
        check_dirs()
        print('Read-only binds already present. No changes.')
        return
    check(set(prior) == {'/archive-ro','/archive-store','/var/www/html'}, 'Unexpected app mounts')
    for item in app['volumes']:
        check(item.get('source') and item['target'] in prior, 'Unexpected app volume')
        kind, path, rw = prior[item['target']]
        check(kind == item['type'] and rw != bool(item.get('read_only')), 'Volume mode drift')
        if kind == 'bind':
            check(path == item['source'], 'Archive source drift')
        else:
            volume = before['volumes'][item['source']]['name']
            check(run('docker','volume','inspect','-f','{{.Mountpoint}}',volume) == path,
                  'Persistent volume drift')
    check({v['target'] for v in app['volumes']} == set(prior), 'Volume missing in Compose')
    with tempfile.TemporaryDirectory(dir=compose.parent) as tmp:
        candidate = Path(tmp)/'candidate.yml'
        candidate.write_bytes(render(old.decode()).encode())
        shutil.copystat(compose,candidate)
        os.chown(candidate,0,compose.stat().st_gid)
        verify_delta(before, resolved(candidate))
        print('Plan: recreate app only, add /datasets and /models read-only. No user grants.',flush=True)
        if not apply:
            return
        backup = compose.with_name(compose.name+'.before-library-'+Path(tmp).name)
        check(not backup.exists() and compose.read_bytes() == old, 'Concurrent Compose edit')
        os.link(compose,backup)
        print('Compose backup',backup,flush=True)
        for name in names:
            source(name)
        os.replace(candidate,compose)
        try:
            restart(prior | added, image, initial, discovery)
            check_dirs()
        except BaseException:
            print('Verification failed. Restoring original Compose and app.',flush=True)
            restore = Path(tmp)/'restore.yml'
            os.link(backup,restore)
            os.replace(restore,compose)
            restart(prior,image,initial,discovery)
            print('Previous app restored and health verified.')
            raise
        print('PASS: UID 99 read-only library binds, archive mounts, OIDC and gateways. No user grants.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args = parser.parse_args()
    try:
        with open('/run/lock/lab-candidate-a1.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            main(args.apply)
    except RuntimeError as e:
        raise SystemExit(str(e)) from None
    except Exception as e:
        raise SystemExit('Bind stage stopped: '+type(e).__name__) from None

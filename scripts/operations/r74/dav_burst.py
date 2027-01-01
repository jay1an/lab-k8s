"""Change only the QA exchange service CPU ceiling. Never touch a student volume."""
import argparse
import copy
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
OPS = ROOT / 'scripts/operations'
sys.path[:0] = [str(OPS / 'r71'), str(OPS)]
from exchange_release import require

QA = '5453e237-fd55-41db-9610-4eb255ae3283'
IMAGE = 'lab.local/lab-exchange-dav@sha256:5224fcd3e2c496df7c6b013942bef7f88811903644d3baac0649e53380685bed'


def check(vol, name, owner=QA):
    require(vol.ns == 'coder-u-' + owner and vol.a['coder_user_id'] == owner
            and vol.phase() == 'ready', 'unexpected binding')
    uid, handle = vol.volume()
    dep = vol.get('deployment', name, '-n', vol.ns)
    meta, spec = dep['metadata'], dep['spec']
    pod = spec['template']['spec']
    container, = pod['containers']
    require(spec['replicas'] == 1 and spec['strategy']['type'] == 'Recreate'
            and not meta.get('deletionTimestamp') and container['image'] == IMAGE
            and container['name'] == 'dav' and container['resources']['requests']['cpu'] == '100m'
            and pod['volumes'][0]['persistentVolumeClaim']['claimName'] == vol.claim, 'unexpected DAV template')
    return (uid, handle, meta['uid']), spec, container['resources']['limits']['cpu']


def change(vol, name, identity, original, previous, wanted, *, owner=QA, before_write=None):
    require(check(vol, name, owner) == (identity, original, previous), 'prior state changed')
    desired = copy.deepcopy(original)
    desired['template']['spec']['containers'][0]['resources']['limits']['cpu'] = wanted
    ops = [dict(op='test', path='/metadata/uid', value=identity[2]),
           dict(op='test', path='/spec', value=original),
           dict(op='replace', path='/spec/template/spec/containers/0/resources/limits/cpu', value=wanted)]
    with vol.publisher(dav=True) as actor:
        for mode in ('server', 'none'):
            if mode == 'none' and before_write:
                before_write()
            out = vol.k(*actor, 'patch', 'deployment', name, '--type=json', '--patch-file=/dev/stdin',
                        '--dry-run=' + mode, '-o', 'json', obj=ops)
            require(json.loads(out)['spec'] == desired, 'unexpected patch result')
    print(vol.k('rollout', 'status', 'deployment/' + name, '-n', vol.ns, '--timeout=110s'))
    require(check(vol, name, owner) == (identity, desired, wanted), 'unexpected live settings')


def run(action):
    from r71 import service_state as backend
    from release_bundle import k
    require(k('config', 'current-context') == 'kubernetes-admin@lab-gpu-cloud', 'cluster')
    services = backend.both()
    require(backend.STATES[backend.step(services)].dav_burst and
            backend.setting(services[backend.runtime], 'LAB_EXCHANGE_DAV_IMAGE') == IMAGE, 'controller not ready')
    if action == 'controller':
        print('PASS Runtime supports DAV CPU promotion')
        return
    import exchange_volume as vol
    require(vol.a['coder_user_id'] == QA, 'wrong owner')
    name = 'exchange-dav-' + vol.sid
    identity, original, previous = check(vol, name)
    require(previous in ('1', '250m'), 'unexpected CPU')
    require(not vol.k('get', 'pods', '-n', vol.ns, '-l', 'app=coder-workspace', '-o', 'name'), 'QA busy')
    require(not vol.k('get', 'rolebinding', 'lab-exchange-dav-publisher', '-n', vol.ns,
                      '--ignore-not-found', '-o', 'name'), 'publisher busy')
    print('PASS QA binding, volume, image and request. Current limit', previous)
    if action == 'check':
        return
    target = '1' if action == 'pilot' else '250m'
    try:
        if previous != target:
            change(vol, name, identity, original, previous, target)
        pod, = vol.get('pods', '-n', vol.ns, '-l', 'app=lab-exchange-dav')['items']
        container, = pod['spec']['containers']
        require(container['resources']['limits']['cpu'] == target and container['image'] == IMAGE
                and pod['status']['containerStatuses'][0]['ready'], 'wrong live DAV service')
        subprocess.run([sys.executable, '-IBu', ROOT / 'scripts/review/r73/upload.py', '--browser', '--timings'],
                       check=True, timeout=220, cwd=ROOT)
        print('PASS QA upload, download, browser, retained binding and CPU limit', target)
    except BaseException:
        if previous == '250m' and target == '1':
            now, current, value = check(vol, name)
            expected = copy.deepcopy(original)
            expected['template']['spec']['containers'][0]['resources']['limits']['cpu'] = target
            if now == identity and current == expected and value == target:
                change(vol, name, identity, current, target, previous)
                print('Reverted QA CPU limit')
        raise


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'pilot', 'restore', 'controller'])
    args = parser.parse_args()
    from r71.rollout_tools import DIRECTORY
    if args.action == 'controller':
        run(args.action)
        sys.exit(0)
    with (DIRECTORY / 'backend.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        run(args.action)

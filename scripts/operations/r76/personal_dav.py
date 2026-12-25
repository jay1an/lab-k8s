"""Upgrade one existing owner DAV in place. No Cloud grant or workspace change."""
import argparse
import copy
import fcntl
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[3]
OPS = ROOT / 'scripts/operations'
sys.path[:0] = [str(OPS / 'r75'), str(OPS)]
import dav_students
from dav_students import dav, require
import release_bundle
from r71.versions import PERSONAL_CONTROLLER, ACCOUNT_CONTROLLER

ACCOUNTS = {'qa': dav.QA, **dav_students.STUDENTS}
LAYOUT = json.loads((ROOT / 'services/lab-runtime/internal/davrelease/release.json').read_text())
SOURCE = 'deploy/coder-candidate/r50/cloud'
LOCK = ROOT / 'target/r71/backend.lock'


def select(username):
    require(release_bundle.k('config', 'current-context') == release_bundle.context, 'cluster')
    owner = ACCOUNTS[username]
    if username != 'qa':
        ns = dav_students.exchange_students.select(username)
        require(ns == 'coder-u-' + owner, 'unexpected student')
    # These modules bind one immutable owner on import.
    import exchange_volume as vol
    require(vol.a['coder_user_id'] == owner and vol.ns == 'coder-u-' + owner, 'wrong binding')
    return vol


def controller(vol):
    dep = vol.get('deployment', 'lab-runtime', '-n', 'lab-runtime-system')
    meta = dep['spec']['template']['metadata']
    require(meta['annotations']['lab.example/binary-sha256'] in (PERSONAL_CONTROLLER.digest, ACCOUNT_CONTROLLER.digest)
            and dep['status']['observedGeneration'] == dep['metadata']['generation']
            and dep['status'].get('availableReplicas') == dep['status'].get('updatedReplicas') == 1,
            'controller not ready')
    for node in ('lab-t4-01', 'lab-t4-02'):
        cached = vol.get('node', node)['status']['images']
        require(any(LAYOUT['init']['image'] in i['names'] for i in cached), 'installer image unavailable')


def bundle(namespace):
    # R79 installs the already verified binary once, in a private immutable
    # package. Every grant checks its digest, chunk identities and installer.
    binary = ROOT / 'target/r79-dav'
    if binary.is_file():
        return checked_bundle(namespace, binary.read_bytes())
    archive = subprocess.check_output(['git', 'archive', LAYOUT['source'], SOURCE], cwd=ROOT)
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tf:
            tf.extractall(tmp, filter='data')
        target = Path(tmp) / 'dav'
        subprocess.run([ROOT.parent / 'tools/go/bin/go', 'build', '-trimpath', '-buildvcs=false',
                        '-ldflags=-s -w', '-o', target, './cmd/exchange-dav'], check=True,
                       env=dict(os.environ, GOPROXY='off', GOTOOLCHAIN='local', CGO_ENABLED='0'),
                       cwd=Path(tmp) / SOURCE)
        return checked_bundle(namespace, target.read_bytes())


def checked_bundle(namespace, binary):
    pack = release_bundle.Release(namespace, 'dav', binary, LAYOUT['digest'])
    sources = LAYOUT['volumes'][0]['projected']['sources']
    require(pack.packed == LAYOUT['packed'] and sources == [
        {'configMap': {'name': pack.key + '-%02d' % i}} for i in range(len(pack.parts))], 'bundle drift')
    require(LAYOUT['init']['command'] == ['/bin/sh', '-ec', release_bundle.installer,
            'install', pack.packed, pack.digest], 'installer drift')
    return pack


def home(vol, owner):
    claim = 'home-' + owner.replace('-', '')
    ns = vol.get('namespace', vol.ns)['metadata']
    anno = ns['annotations']
    require(ns['labels'].get('lab.example/suspended') != 'true'
            and anno['lab.example/home-ready'] == 'true'
            and anno['lab.example/home-claim'] == claim, 'Home is unavailable')
    pvc = vol.get('pvc', claim, '-n', vol.ns)
    meta, spec = pvc['metadata'], pvc['spec']
    handle = spec['volumeName']
    require(meta['labels']['lab.example/owner-id'] == owner and handle == 'pvc-' + meta['uid']
            and not meta.get('deletionTimestamp') and pvc['status']['phase'] == 'Bound'
            and spec['accessModes'] == ['ReadWriteMany'] and spec['storageClassName'] == 'lab-home-longhorn',
            'Home binding changed')
    pv = vol.get('pv', handle)['spec']
    require(pv['claimRef']['uid'] == meta['uid'] and pv['csi']['driver'] == 'driver.longhorn.io'
            and pv['csi']['volumeHandle'] == handle, 'Home export changed')
    return claim, handle


def candidate(original, binding, layout=LAYOUT):
    claim, handle = binding
    result = copy.deepcopy(original)
    pod = result['template']['spec']
    app, = pod['containers']
    require(len(pod['volumes']) == len(app['volumeMounts']) == 3 and 'initContainers' not in pod
            and 'command' not in app and len(app['args']) == 8, 'unexpected base')
    pod['initContainers'] = [layout['init']]
    pod['volumes'].extend(layout['volumes'])
    pod['volumes'].append({'name': 'personal', 'persistentVolumeClaim': {'claimName': claim}})
    app['volumeMounts'].extend(layout['mounts'])
    app['command'] = layout['command']
    app['args'].append('--home-source=' + handle)
    return result


def prior(current, binding):
    result = copy.deepcopy(current)
    pod = result['template']['spec']
    app, = pod['containers']
    del pod['initContainers'], app['command'], pod['volumes'][3:], app['volumeMounts'][3:], app['args'][8:]
    require(candidate(result, binding) == current, 'unrecognized DAV release')
    return result


def change(vol, name, identity, before, after, idle):
    patch = [dict(op='test', path='/metadata/uid', value=identity[2]),
             dict(op='test', path='/spec', value=before),
             dict(op='replace', path='/spec/template/spec', value=after['template']['spec'])]
    with vol.publisher(dav=True) as actor:
        for mode in ('server', 'none'):
            if mode == 'none':
                idle()
            raw = vol.k(*actor, 'patch', 'deployment', name, '--type=json', '--patch-file=/dev/stdin',
                        '--dry-run=' + mode, '-o', 'json', obj=patch)
            actual = json.loads(raw)['spec']
            require(actual == after, 'admission changed DAV layout')
    print(vol.k('-n', vol.ns, 'rollout', 'status', 'deployment/' + name, '--timeout=115s'))
    dav_students.ready(vol, '1')


def run(username, action):
    vol = select(username)
    import exchange_dav_live as live
    controller(vol)
    owner = ACCOUNTS[username]
    binding = home(vol, owner)
    name = 'exchange-dav-' + vol.sid
    identity, old, limit = dav.check(vol, name, owner)
    require(limit == '1' and identity[1] != binding[1], 'unexpected DAV or Home')
    active = 'initContainers' in old['template']['spec']
    base = prior(old, binding) if active else old
    dav_students.ready(vol, limit)
    live.probe()
    print('PASS', username, 'bound personal disk. DAV views installed', active)
    if action == 'verify':
        require(active, 'personal DAV not installed')
        return
    if action == 'check':
        bundle(vol.ns).install(dry=True)
        return
    if (action == 'apply') == active:
        return
    if action == 'restore':
        # Do not leave visible folders pointing at an absent backend.
        import exchange_cloud_live as cloud
        result = cloud.php(r'''
            require "lib/base.php";
            $sid = json_decode(stream_get_contents(STDIN), true);
            $config = \OCP\Server::get(\OCP\IConfig::class);
            if ($config->getAppValue('lab_exchange_dav','views-'.$sid,'') !== '') exit(1);
        ''', vol.sid)
        require(result.returncode == 0, 'disable the Cloud views before reverting DAV')
        target = base
    else:
        bundle(vol.ns).install(dry=False)
        target = candidate(base, binding)
    idle = dav_students.idle_guard(vol, name, limit)
    require(home(vol, owner) == binding and dav.check(vol, name, owner) == (identity, old, limit),
            'published state changed while waiting for idle')
    try:
        change(vol, name, identity, old, target, idle)
        require(home(vol, owner) == binding and dav.check(vol, name, owner) == (identity, target, limit),
                'live DAV or Home drift')
        live.probe()
    except BaseException:
        if dav.check(vol, name, owner) == (identity, target, limit):
            change(vol, name, identity, target, old, lambda: None)
            live.probe()
            print('PASS restored previous DAV on the same claims')
        raise
    print('PASS', username, action, 'DAV only. Existing Cloud grants unchanged.')


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('username', choices=ACCOUNTS)
    parser.add_argument('action', choices=('check', 'apply', 'verify', 'restore'))
    args = parser.parse_args()
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        run(args.username, args.action)

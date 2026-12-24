"""Compare two pinned exchange servers over loopback on a new disposable RWX disk."""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent / 'r71'), str(ROOT / 'deploy/coder-candidate/r50/cloud/tests'),
                str(ROOT / 'scripts/operations/r73')]
import trial_disk as disk
import support
from dav_image import PROGRAMS as PINS

SERVE = """
from pathlib import Path
import os, subprocess, time, ssl, urllib.request
while not Path('/qa/start').is_file():
    time.sleep(0.2)
context=ssl.create_default_context(cafile='/qa/ca')
for name, port in [('current',8443),('candidate',8444)]:
    child = subprocess.Popen(['/qa/'+name, '--listen=127.0.0.1:'+str(port), '--data-dir=/data',
        '--auth-file=/qa/auth', '--tls-cert=/qa/cert', '--tls-key=/qa/key', '--expected-fstype=nfs4',
        '--expected-source='+os.environ['TEST_PV'], '--expected-uid='+str(os.getuid())])
    for _ in range(80):
        if child.poll() is not None:
            raise RuntimeError('test server stopped')
        try:
            with urllib.request.urlopen('https://127.0.0.1:%s/healthz'%port, context=context, timeout=2) as r:
                if r.status == 200: break
        except OSError:
            time.sleep(0.1)
    else:
        raise RuntimeError('test server did not become healthy')
Path('/qa/ready').touch()
time.sleep(240)
"""
INSTALL = """
import hashlib, os, sys
raw = sys.stdin.buffer.read()
if hashlib.sha256(raw).hexdigest() != sys.argv[2]: raise RuntimeError('transfer changed')
name='/qa/'+sys.argv[1]
with open(name, 'xb') as output: output.write(raw)
os.chmod(name, 0o700 if sys.argv[1] in ('current', 'candidate') else 0o600)
"""


def pod(trial, image, node, pv):
    uid = 200000 + secrets.randbelow(700000)
    def container(name, command, mounts, limit):
        return dict(name=name, image=image, imagePullPolicy='Never', command=['python3', '-IB', '-c', command],
                    securityContext=dict(allowPrivilegeEscalation=False, readOnlyRootFilesystem=True,
                                         privileged=False, capabilities=dict(drop=['ALL'])),
                    resources=dict(requests=dict(cpu='100m', memory='128Mi'),
                                   limits=dict(cpu=limit, memory='256Mi')), volumeMounts=mounts)

    ram = dict(name='ram', mountPath='/qa')
    setup = container('prepare', "import os; os.mkdir('/disk/files', 0o700); os.chmod('/disk/files', 0o700)",
                      [dict(name='disk', mountPath='/disk')], '250m')
    server = container('server', SERVE, [ram, dict(name='disk', mountPath='/data', subPath='files')], '250m')
    server['env'] = [dict(name='TEST_PV', value=pv)]
    client = container('client', 'import time; time.sleep(240)', [dict(ram, readOnly=True)], '1')
    return dict(apiVersion='v1', kind='Pod', metadata=dict(name=trial),
                spec=dict(automountServiceAccountToken=False, restartPolicy='Never', enableServiceLinks=False,
                          nodeSelector={'kubernetes.io/hostname': node}, activeDeadlineSeconds=240,
                          terminationGracePeriodSeconds=1,
                          securityContext=dict(runAsNonRoot=True, runAsUser=uid, runAsGroup=uid, fsGroup=uid,
                                               seccompProfile=dict(type='RuntimeDefault')),
                          initContainers=[setup], containers=[server, client],
                          volumes=[dict(name='ram', emptyDir=dict(medium='Memory', sizeLimit='32Mi')),
                                   dict(name='disk', persistentVolumeClaim=dict(claimName=trial))]))


def exercise(trial, binaries):
    def execute(container, *args, data=b''):
        return subprocess.check_output(['kubectl', '--context', disk.CONTEXT, '-n', disk.NS, 'exec', '-i',
                                        trial, '-c', container, '--', 'python3', '-IB', *args],
                                       input=data, timeout=120)

    with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp:
        ca, cert, key = support.make_certs(tmp)
        password = secrets.token_hex(24).encode()
        cfg = dict(enabled=True, nc_uid='qa', storage_id='1' * 32, generation=1, username='qa',
                   password_sha256=hashlib.sha256(password).hexdigest())
        files = {**binaries, 'ca': ca.read_bytes(), 'cert': cert.read_bytes(), 'key': key.read_bytes(),
                 'test-auth': password, 'auth': json.dumps(cfg).encode(), 'start': b'1'}
        for name, raw in files.items():
            execute('server', '-c', INSTALL, name, hashlib.sha256(raw).hexdigest(), data=raw)
    disk.wait(lambda: execute('client', '-c', "import os; print(os.path.isfile('/qa/ready'))") == b'True\n',
              'server startup', 25)
    print(execute('client', '-', data=(HERE / 'dav_sample.py').read_bytes()).decode().strip())


def run(node, binaries):
    _, image = disk.preflight()
    sc = disk.get('sc', 'lab-exchange-longhorn')
    params = dict(sc['parameters'], numberOfReplicas='1')
    disk.require(sc['provisioner'] == 'driver.longhorn.io' and params == dict(
        dataLocality='disabled', fsType='ext4', numberOfReplicas='1', shareManagerNodeSelector='lab.example/role:compute'),
        'exchange class changed')
    trial = 'r73-dav-' + secrets.token_hex(6)
    print('Isolated trial', trial, node, flush=True)
    with ExitStack() as stack:
        disk.create(stack, trial, dict(apiVersion='storage.k8s.io/v1', kind='StorageClass', metadata=dict(name=trial),
                                      provisioner=sc['provisioner'], parameters=params,
                                      reclaimPolicy='Delete', volumeBindingMode='Immediate'))
        claim = disk.create(stack, trial, dict(apiVersion='v1', kind='PersistentVolumeClaim', metadata=dict(name=trial),
                            spec=dict(storageClassName=trial, volumeMode='Filesystem', accessModes=['ReadWriteMany'],
                                      resources=dict(requests=dict(storage='1Gi')))))
        pv = 'pvc-' + claim['metadata']['uid']
        disk.wait(lambda: disk.get('pvc', trial)['status'].get('phase') == 'Bound', 'claim binding')
        spec = disk.get('pv', pv)['spec']
        disk.require(spec['storageClassName'] == trial and spec['persistentVolumeReclaimPolicy'] == 'Delete'
                     and spec['claimRef']['uid'] == claim['metadata']['uid'] and spec['claimRef']['namespace'] == disk.NS
                     and spec['csi']['volumeHandle'] == pv, 'trial volume drift')
        disk.create(stack, trial, pod(trial, image, node, pv))
        disk.wait(lambda: all(c.get('ready') for c in disk.get('pod', trial)['status'].get('containerStatuses', []))
                  and disk.get('pod', trial)['status']['phase'] == 'Running', 'trial containers', 105)
        exercise(trial, binaries)
    disk.wait(lambda: not disk.get('pv', pv) and not disk.get('volumes.longhorn.io', pv, disk.LH), 'CSI cleanup')
    print('PASS isolated resources and Longhorn volume removed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trial', required=True, choices=disk.COMPUTE)
    for label in PINS:
        parser.add_argument('--' + label, type=Path, required=True)
    args = parser.parse_args()
    programs = {name: getattr(args, name).read_bytes() for name in PINS}
    disk.require(all(hashlib.sha256(raw).hexdigest() == PINS[name] for name, raw in programs.items()), 'binary drift')
    run(args.trial, programs)

"""Exercise both real public roots and /input without a user session or a GPU.

Use static, pre-bound Retain claims in a throwaway, network-denied namespace.
Only inspect mount metadata. The script, project and output live in emptyDir.
"""

from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'scripts/operations'), str(ROOT / 'scripts/review/r58')]
import exchange_admission_trial as trial
from job_check import image
from r71.versions import CURRENT

SERVER = '192.168.1.201'
SOURCES = ('datasets', 'models')
NODES = ('lab-t4-01', 'lab-t4-02')
RUNNER = 'services/lab-runtime/internal/training/runner.py'
# The child process sees the same command and read-only mounts as production.
CHECK = r"""
from pathlib import Path
import os, sys, uuid
assert os.getuid() == 11002 and not Path('/var/run/secrets/kubernetes.io').exists()
source = sys.argv[1]
assert source in ('datasets', 'models')
mounts = {}
for line in Path('/proc/self/mountinfo').read_text().splitlines():
    fields = line.split()
    if fields[4] in ('/input', '/' + source):
        split = fields.index('-')
        assert fields[split+1] in ('nfs', 'nfs4') and 'ro' in fields[5].split(',')
        mounts[fields[4]] = fields[split+2]
assert len(mounts) == 2 and set(mounts.values()) == {'192.168.1.201:/nas/' + source}
Path('runner.py').write_text(sys.argv[2])
sys.path.insert(0, '/tmp')
import runner
home = Path('/tmp/home')
home.mkdir()
(home/'ignore.txt').write_text('must not be copied')
(home/'one.py').write_text('''import os, sys
assert sys.argv[1] == '/input'
assert os.path.samefile('/input', sys.argv[2])
assert os.statvfs('/input').f_flag & os.ST_RDONLY
assert os.access('/input', os.R_OK | os.X_OK)
assert not os.path.exists('ignore.txt')
print("PASS root and standalone entry")
''')
task = str(uuid.uuid4())
spec = dict(project='one.py', script='one.py', single_file=True, input_source=source,
            input='.', args=['/input', '/' + source], launcher='python', gpu_count=1)
digest = runner.prepare(spec, task, home)
run = home / 'LabRuns' / task
assert [p.name for p in (run/'project').iterdir()] == ['one.py']
assert runner.train(spec, digest, str(run)) == 0
print("PASS scope and read-only alias")
"""


def shares(volumes, namespace):
    for source in SOURCES:
        name = trial.tag + '-' + source
        size = {'storage': '1Gi'}
        csi = dict(
            driver='nfs.csi.k8s.io',
            readOnly=True,
            volumeHandle=name,
            volumeAttributes=dict(server=SERVER, share='/nas/' + source),
        )
        trial.add(
            volumes,
            'PersistentVolume',
            name,
            spec=dict(
                capacity=size,
                persistentVolumeReclaimPolicy='Retain',
                accessModes=['ReadOnlyMany'],
                storageClassName='',
                mountOptions=['ro'],
                csi=csi,
                claimRef=dict(name=source, namespace=trial.tag),
            ),
        )
        trial.add(
            namespace,
            'PersistentVolumeClaim',
            source,
            ns=trial.tag,
            spec=dict(
                volumeName=name,
                accessModes=['ReadOnlyMany'],
                storageClassName='',
                resources=dict(requests=size),
            ),
        )


def probe(namespace, node, source, runner):
    limits = {'cpu': '250m', 'memory': '192Mi', 'ephemeral-storage': '64Mi'}
    container = dict(
        name='check',
        image=image,
        imagePullPolicy='Never',
        workingDir='/tmp',
        command=['/opt/py313/bin/python', '-I', '-B', '-c', CHECK, source, runner],
        env=[dict(name='NVIDIA_VISIBLE_DEVICES', value='void')],
        resources=dict(requests=limits, limits=limits),
        securityContext=dict(
            allowPrivilegeEscalation=False, readOnlyRootFilesystem=True, capabilities=dict(drop=['ALL'])
        ),
        volumeMounts=[
            dict(name='tmp', mountPath='/tmp'),
            dict(name=source, mountPath='/input', readOnly=True),
            dict(name=source, mountPath='/' + source, readOnly=True),
        ],
    )
    spec = dict(
        automountServiceAccountToken=False,
        enableServiceLinks=False,
        restartPolicy='Never',
        priorityClassName='lab-batch',
        activeDeadlineSeconds=60,
        terminationGracePeriodSeconds=3,
        nodeSelector={'lab.example/role': 'compute', 'kubernetes.io/hostname': node},
        securityContext=dict(
            runAsNonRoot=True,
            runAsUser=11002,
            runAsGroup=11002,
            seccompProfile=dict(type='RuntimeDefault'),
        ),
        volumes=[
            dict(name='tmp', emptyDir=dict(sizeLimit='32Mi')),
            dict(name=source, persistentVolumeClaim=dict(claimName=source, readOnly=True)),
        ],
        containers=[container],
    )
    name = source + '-' + node
    pod = trial.add(namespace, 'Pod', name, ns=trial.tag, spec=spec)
    end = time.monotonic() + 80
    while time.monotonic() < end:
        state = json.loads(trial.kub('-n', trial.tag, 'get', 'pod', name, '-o', 'json'))
        trial.check(state['metadata']['uid'] == pod['metadata']['uid'], 'unexpected probe')
        phase = state['status']['phase']
        if phase in ('Succeeded', 'Failed'):
            result = trial.kub('-n', trial.tag, 'logs', name).decode().splitlines()
            trial.check(
                state['spec']['nodeName'] == node
                and phase == 'Succeeded'
                and 'PASS root and standalone entry' in result
                and 'PASS scope and read-only alias' in result,
                'unexpected probe output',
            )
            print('PASS', node, '/' + source, 'same NFS mount at /input, single file only', flush=True)
            return
        time.sleep(1)
    raise RuntimeError('probe deadline exceeded')


def main():
    trial.check(
        sys.argv[1:] == ['--verify']
        and trial.kub('config', 'current-context').decode().strip() == 'kubernetes-admin@lab-gpu-cloud',
        'expected --verify and lab context',
    )
    priority = json.loads(trial.kub('get', 'priorityclass', 'lab-batch', '-o', 'json'))
    trial.check(priority['preemptionPolicy'] == 'Never' and priority['value'] < 0, 'unexpected priority')
    script = subprocess.check_output(['git', 'show', CURRENT.controller.source + ':' + RUNNER], cwd=ROOT)
    trial.check(script == (ROOT / RUNNER).read_bytes(), 'unexpected runtime version')
    # Remove Pods and claims before their Retain PV objects, including on error.
    with ExitStack() as volumes, ExitStack() as namespace:
        trial.add(
            namespace, 'Namespace', trial.tag, labels={'pod-security.kubernetes.io/enforce': 'restricted'}
        )
        print('Isolated CPU probes', trial.tag, flush=True)
        trial.add(
            namespace,
            'NetworkPolicy',
            'deny',
            'networking.k8s.io/v1',
            trial.tag,
            spec=dict(podSelector={}, policyTypes=['Ingress', 'Egress']),
        )
        shares(volumes, namespace)
        for node in NODES:
            for source in SOURCES:
                probe(namespace, node, source, script.decode())
    print('PASS temporary namespace and static claims removed. No NAS files read or written.')


if __name__ == '__main__':
    main()

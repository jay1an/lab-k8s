"""Exercise the read-only /input alias without a user session or a GPU.

--verify uses static, pre-bound Retain claims, inspecting only NFS mount metadata.
--sample uses only memory volumes to test real subPath mounts and sample bytes.
Both run in a throwaway, network-denied namespace.
"""

import argparse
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
PYTHON = ['/opt/py313/bin/python', '-I', '-B', '-c']
START = r"""
from pathlib import Path
import os, sys, uuid
assert os.getuid() == 11002 and not Path('/var/run/secrets/kubernetes.io').exists()
source = sys.argv[1]
assert source in ('datasets', 'models')
Path('runner.py').write_text(sys.argv[2])
sys.path.insert(0, '/tmp')
import runner
home = Path('/tmp/home')
home.mkdir()
task = str(uuid.uuid4())
"""
ROOT_CHECK = START + r"""
mounts = {}
for line in Path('/proc/self/mountinfo').read_text().splitlines():
    fields = line.split()
    if fields[4] in ('/input', '/' + source):
        split = fields.index('-')
        assert fields[split+1] in ('nfs', 'nfs4') and 'ro' in fields[5].split(',')
        mounts[fields[4]] = fields[split+2]
assert len(mounts) == 2 and set(mounts.values()) == {'192.168.1.201:/nas/' + source}
(home/'ignore.txt').write_text('must not be copied')
(home/'one.py').write_text('''import os, sys
assert sys.argv[1] == '/input'
assert os.path.samefile('/input', sys.argv[2])
assert os.statvfs('/input').f_flag & os.ST_RDONLY
assert os.access('/input', os.R_OK | os.X_OK)
assert not os.path.exists('ignore.txt')
print("PASS root and standalone entry")
''')
spec = dict(project='one.py', script='one.py', single_file=True, input_source=source,
            input='.', args=['/input', '/' + source], launcher='python', gpu_count=1)
digest = runner.prepare(spec, task, home)
run = home / 'LabRuns' / task
assert [p.name for p in (run/'project').iterdir()] == ['one.py']
assert runner.train(spec, digest, str(run)) == 0
print("PASS scope and read-only alias")
"""

# The same relative name as the Job builder test. Only the init container has
# write access to this fixture, which never shares a volume with the NAS.
SUBDIR = '图像 集/训练'
SEED = r"""
from pathlib import Path
import sys
selected = Path(sys.argv[1])
selected.mkdir(parents=True)
(selected/'样本.csv').write_text('42')
(selected.parent/'样本.csv').write_text('13')
"""
SAMPLE_CHECK = START + r"""
subdir = sys.argv[3]
assert os.path.samefile('/input', Path('/')/source/subdir)
project = home/'projects/demo'
(project/'src').mkdir(parents=True)
(project/subdir).mkdir(parents=True)
(project/subdir/'样本.csv').write_text('7')
(project/'config.txt').write_text('20')
(project/'src/fit.py').write_text('''import os, sys
from pathlib import Path
assert sys.argv[1:] == ['--data', '/input', '--epochs', Path('config.txt').read_text()]
data = Path(sys.argv[2])
assert os.statvfs(data).f_flag & os.ST_RDONLY
assert (data/'样本.csv').read_text() == '42'
assert Path('图像 集/训练/样本.csv').read_text() == '7'
print("PASS nested entry and selected bytes")
''')
spec = dict(project='projects/demo', script='src/fit.py', input_source=source, input=subdir,
            args=['--data','/input','--epochs','20'], launcher='python', gpu_count=1)
try:
    runner.prepare(dict(spec, input='missing'), task, home)
except FileNotFoundError:
    assert not (home/'LabRuns').exists()
else:
    raise AssertionError('missing input accepted')
digest = runner.prepare(spec, task, home)
run = home/'LabRuns'/task
assert runner.train(spec, digest, str(run)) == 0
assert (run/'project'/subdir/'样本.csv').read_text() == '7'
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


def probe_spec(node, source, runner, sample):
    limits = {'cpu': '250m', 'memory': '192Mi', 'ephemeral-storage': '64Mi'}
    if sample:
        data = dict(name='sample', emptyDir=dict(medium='Memory', sizeLimit='1Mi'))
        command = [*PYTHON, SAMPLE_CHECK, source, runner, SUBDIR]
    else:
        data = dict(name=source, persistentVolumeClaim=dict(claimName=source, readOnly=True))
        command = [*PYTHON, ROOT_CHECK, source, runner]
    selected = dict(name=data['name'], mountPath='/input', readOnly=True)
    if sample:
        selected['subPath'] = SUBDIR
    container = dict(
        name='check',
        image=image,
        imagePullPolicy='Never',
        workingDir='/tmp',
        command=command,
        env=[dict(name='NVIDIA_VISIBLE_DEVICES', value='void')],
        resources=dict(requests=limits, limits=limits),
        securityContext=dict(
            allowPrivilegeEscalation=False, readOnlyRootFilesystem=True, capabilities=dict(drop=['ALL'])
        ),
        volumeMounts=[
            dict(name='tmp', mountPath='/tmp'),
            selected,
            dict(name=data['name'], mountPath='/' + source, readOnly=True),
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
        volumes=[dict(name='tmp', emptyDir=dict(medium='Memory', sizeLimit='32Mi')), data],
        containers=[container],
    )
    if sample:
        spec['initContainers'] = [dict(container, name='seed', command=[*PYTHON, SEED, SUBDIR],
                                       volumeMounts=[dict(name='sample', mountPath='/tmp')])]
    return spec


def probe(namespace, node, source, runner, sample):
    spec = probe_spec(node, source, runner, sample)
    name = source + '-' + node
    pod = trial.add(namespace, 'Pod', name, ns=trial.tag, spec=spec)
    end = time.monotonic() + 80
    while time.monotonic() < end:
        state = json.loads(trial.kub('-n', trial.tag, 'get', 'pod', name, '-o', 'json'))
        trial.check(state['metadata']['uid'] == pod['metadata']['uid'], 'unexpected probe')
        phase = state['status']['phase']
        if phase in ('Succeeded', 'Failed'):
            result = trial.kub('-n', trial.tag, 'logs', name, '-c', 'check').decode().splitlines()
            expected = 'nested entry and selected bytes' if sample else 'root and standalone entry'
            trial.check(
                state['spec']['nodeName'] == node
                and phase == 'Succeeded'
                and 'PASS ' + expected in result
                and 'PASS scope and read-only alias' in result,
                'unexpected probe output',
            )
            print('PASS', node, '/' + source, expected, 'at /input', flush=True)
            return
        time.sleep(1)
    raise RuntimeError('probe deadline exceeded')


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--verify', action='store_true', help='check read-only NFS root mounts')
    mode.add_argument('--sample', action='store_true', help='check nested directories in memory only')
    sample = parser.parse_args().sample
    trial.check(
        trial.kub('config', 'current-context').decode().strip() == 'kubernetes-admin@lab-gpu-cloud',
        'expected lab context',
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
        if not sample:
            shares(volumes, namespace)
        for node in NODES:
            for source in SOURCES:
                probe(namespace, node, source, script.decode(), sample)
    print('PASS temporary resources removed. No NAS files read or written.')


if __name__ == '__main__':
    main()

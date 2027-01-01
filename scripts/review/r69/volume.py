"""Run the embedded job commands with a synthetic RAM home, no student PVC or GPU."""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[3]
SERVICE = ROOT / 'services/lab-runtime'
sys.path.insert(0, str(ROOT / 'scripts/operations'))
sys.path.insert(0, str(SERVICE / 'internal/training'))
import exchange_admission_trial as t
from lab_runner.preparation import prepare as prepare_project

TASK = str(uuid.uuid4())
SPEC = dict(project='演示', script='train.py', args=[], input='演示/样本/train 1', minutes=5, cpu=1, memory_gib=2)
SAMPLE = """
from pathlib import Path
import errno
import os
alias = Path('样本/train 1')
assert alias.samefile('/input')
for where in alias, Path('/input'):
    assert os.statvfs(where).f_flag & os.ST_RDONLY
    assert (where / 'large').stat().st_size == 600 << 20
    assert (where / 'file').read_bytes() == b'input'
    try:
        (where / 'extra').write_text('x')
    except OSError as e:
        assert e.errno == errno.EROFS
    else:
        raise AssertionError('input writable')
Path('样本/output').write_bytes(b'ok')
assert not Path('/source').exists()
assert not Path('/var/run/secrets/kubernetes.io/serviceaccount/token').exists()
print('PASS read-only /input, original relative path and writable output')
"""
POPULATE = f"""
from pathlib import Path
src = Path('演示')
data = src / '样本/train 1'
data.mkdir(parents=True)
(src / 'train.py').write_text({SAMPLE!r})
(data / 'file').write_bytes(b'input')
with (data / 'large').open('wb') as f:
    f.truncate(600 << 20)
"""
VERIFY = f"""
from pathlib import Path
root = Path('/source')
run = root / 'LabRuns' / {TASK!r}
assert set(p.name for p in root.iterdir()) == {{'LabRuns', '演示'}}
assert (root / '演示/train.py').read_text() == {SAMPLE!r}
assert not (root / '演示/样本/output').exists()
assert list((run / 'project/样本/train 1').iterdir()) == []
assert (run / 'project/样本/output').read_bytes() == b'ok'
assert (run / 'console.log').read_text().startswith('PASS read-only')
print('PASS large input excluded, no extra top-level paths, source intact')
"""


def render(exchange=False):
    with tempfile.TemporaryDirectory() as tmp:
        original = os.getcwd()
        try:
            os.chdir(tmp)
            exec(POPULATE, {})
            digest = prepare_project(SPEC, TASK, tmp)
        finally:
            os.chdir(original)
    data = dict(id=TASK, owner=str(uuid.uuid4()), uid=31101, spec=SPEC, phase_seconds=255,
                volume='pvc-' + str(uuid.uuid4()),
                deadline=(datetime.now(timezone.utc) + timedelta(minutes=4)).isoformat())
    if exchange:
        # The content digest is independent of the source disk. Seed the
        # same bytes in an entirely separate, read-only volume in the Pod.
        pvc = str(uuid.uuid4())
        data.update(spec=dict(SPEC, project_source='exchange', input_source='exchange'),
                    exchange=dict(storage_id=uuid.uuid4().hex, generation=1,
                                  pvc_uid=pvc, volume_handle='pvc-' + pvc))
    result = []
    for phase, status, contract in [('prepare', 'preparing', ''), ('train', 'starting', digest)]:
        plan = dict(data, phase=phase, status=status, contract=contract)
        raw = subprocess.check_output([ROOT.parent / 'tools/go/bin/go', 'run', './cmd/lab-training-review'],
                                      cwd=SERVICE, input=json.dumps(plan).encode(), timeout=80,
                                      env=dict(os.environ, GOPROXY='off', GOTOOLCHAIN='local'))
        result.append(json.loads(raw)['spec']['template']['spec']['containers'][0])
    return result


def test(scope, node, prepare, train, *, exchange=False):
    def container(name, cmd, mounts):
        return dict(name=name, image=prepare['image'], imagePullPolicy='Never', command=cmd,
                    env=[dict(name='NVIDIA_VISIBLE_DEVICES', value='void'), dict(name='HOME', value='/tmp')],
                    resources=dict(requests=dict(cpu='100m', memory='96Mi'), limits=dict(cpu='500m', memory='160Mi')),
                    securityContext=prepare['securityContext'], volumeMounts=mounts)

    raw = [dict(name='home', mountPath='/source')]
    populate = "import os; os.chdir('/source')\n" + POPULATE
    verify = VERIFY
    if exchange:
        raw.append(dict(name='exchange', mountPath='/seed'))
        populate = "import os; os.mkdir('/seed/files'); os.chdir('/seed/files')\n" + POPULATE
        verify = VERIFY.replace("{'LabRuns', '演示'}", "{'LabRuns'}").replace(
            "root / '演示/", "Path('/seed/files') / '演示/")
        verify += "\nassert not Path('/seed/files/LabRuns').exists()\n"
        assert all(m['mountPath'] != '/exchange' for m in train['volumeMounts'])
    cmd = prepare['command'][:4]
    spec = dict(automountServiceAccountToken=False, enableServiceLinks=False, restartPolicy='Never',
                priorityClassName='lab-batch', activeDeadlineSeconds=74,
                securityContext=dict(runAsNonRoot=True, runAsUser=31101, runAsGroup=31101, fsGroup=31101,
                                     seccompProfile=dict(type='RuntimeDefault')),
                nodeSelector={'kubernetes.io/hostname': node, 'lab.example/role': 'compute'},
                volumes=[dict(name=name, emptyDir=dict(medium='Memory', sizeLimit='32Mi')) for name in ('home', 'tmp')],
                initContainers=[container('seed', cmd + [populate], raw),
                                container('prepare', prepare['command'], prepare['volumeMounts']),
                                container('train', train['command'], train['volumeMounts'])],
                containers=[container('verify', cmd + [verify], raw)])
    if exchange:
        spec['volumes'].append(dict(name='exchange', emptyDir=dict(medium='Memory', sizeLimit='32Mi')))
    spec['volumes'].append(dict(name='shm', emptyDir=dict(medium='Memory', sizeLimit='8Mi')))
    t.add(scope, 'Pod', node, ns=t.tag, spec=spec)

    def kub(*args):
        return t.kub('-n', t.tag, *args)

    for _ in range(70):
        status = json.loads(kub('get', 'pod', node, '-o', 'json'))['status']
        if status['phase'] in ('Succeeded', 'Failed'):
            break
        time.sleep(1)
    else:
        raise RuntimeError(node + ' timed out')
    for c in status.get('initContainerStatuses', []) + status.get('containerStatuses', []):
        if 'terminated' in c['state']:
            log = kub('logs', node, '-c', c['name']).decode().strip()
            if log:
                print(node, c['name'], log[:480])
    t.check(status['phase'] == 'Succeeded', node + ' temporary job failed')


if __name__ == '__main__':
    t.check(sys.argv[1:] in (['--verify'], ['--verify','--exchange']) and t.kub('config', 'current-context').decode().strip() ==
            'kubernetes-admin@lab-gpu-cloud', 'mode or context')
    experimental = '--exchange' in sys.argv
    commands = render(experimental)
    t.check(commands[0]['image'] == commands[1]['image'] and
            commands[0]['image'] == 'lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed',
            'unknown image')
    with ExitStack() as scope:
        t.add(scope, 'Namespace', t.tag, labels={'pod-security.kubernetes.io/enforce': 'restricted'})
        print('Temporary namespace', t.tag)
        t.add(scope, 'NetworkPolicy', 'deny', 'networking.k8s.io/v1', t.tag,
              spec=dict(podSelector={}, policyTypes=['Ingress', 'Egress']))
        for node in ('lab-t4-01', 'lab-t4-02'):
            test(scope, node, *commands, exchange=experimental)
    print('PASS both nodes, temporary namespace removed. No claim, GPU or user data.')

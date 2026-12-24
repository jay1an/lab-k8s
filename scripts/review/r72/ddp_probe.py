"""Exercise the actual launcher and student DDP example, sequentially on two idle T4 nodes."""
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

GPU = 'nvidia.com/gpu'
NODES = ('lab-t4-01', 'lab-t4-02')
DRIVER = """
from pathlib import Path
import os, sys, subprocess
assert not Path('/var/run/secrets/kubernetes.io/serviceaccount/token').exists()
assert os.getuid() != 0
print('Python', sys.version.split()[0], flush=True)
subprocess.run(['nvidia-smi','--query-gpu=index,name,memory.total,driver_version,compute_cap','--format=csv'],check=True)
Path('train_ddp.py').write_text(sys.argv[1])
Path('runner.py').write_text(sys.argv[2])
sys.path.insert(0, '/tmp')
import runner
spec = dict(script='train_ddp.py', args=[], launcher='torchrun', gpu_count=2)
env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
cmd = runner.training_command(spec, env)
subprocess.run(cmd, env=env, check=True, timeout=95)
import torch
print('PyTorch', torch.__version__, 'CUDA', torch.version.cuda, flush=True)
import ctypes
version = ctypes.c_int()
status = ctypes.CDLL('libcudart.so.12').cudaRuntimeGetVersion(ctypes.byref(version))
assert status == 0 and version.value == 12080
print('libcudart', version.value)
assert torch.cuda.device_count() == 2 and torch.version.cuda == '12.8'
assert torch.__version__ == '2.7.1+cu128'
saved, = list(Path('outputs').glob('*.pt'))
model = torch.nn.Linear(1,1)
model.load_state_dict(torch.load(saved, map_location='cpu', weights_only=True))
assert abs(model.weight.item() - 3) < 0.1 and abs(model.bias.item() - 2) < 0.1
print('PASS two GPUs, NCCL, one CPU-readable checkpoint. cuDNN',torch.backends.cudnn.version())
"""


def source(name):
    data = subprocess.check_output(['git', 'show', 'HEAD:' + name], cwd=ROOT)
    trial.check(data == (ROOT / name).read_bytes(), 'commit test inputs first')
    return data.decode()


def idle():
    nodes = json.loads(trial.kub('get', 'nodes', '-o', 'json'))['items']
    usable = {n['metadata']['name'] for n in nodes
              if n['metadata']['labels'].get('lab.example/gpu-model') == 'Tesla-T4'
              and n['status']['allocatable'].get(GPU) == '2'
              and any(image in i['names'] for i in n['status']['images'])
              and not n['spec'].get('unschedulable')
              and any(c['type'] == 'Ready' and c['status'] == 'True' for c in n['status']['conditions'])}
    trial.check(set(NODES) <= usable, 'need both ready, image-cached T4 nodes')
    pods = json.loads(trial.kub('get', 'pods', '-A', '--field-selector',
                                'status.phase!=Failed,status.phase!=Succeeded', '-o', 'json'))['items']
    for item in pods:
        spec = item['spec']
        for c in spec['containers'] + spec.get('initContainers', []):
            for group in ('requests', 'limits'):
                trial.check(not int(c.get('resources', {}).get(group, {}).get(GPU, 0)), 'GPU in use')


def probe(stack, node, example, runner):
    idle()
    resources = {'cpu': '1', 'memory': '2Gi', GPU: '2', 'ephemeral-storage': '128Mi'}
    container = dict(
        name='train', image=image, imagePullPolicy='Never', workingDir='/tmp',
        command=['/opt/py313/bin/python', '-I', '-B', '-c', DRIVER, example, runner],
        env=[dict(name='HOME', value='/tmp')], resources=dict(requests=resources, limits=resources),
        securityContext=dict(allowPrivilegeEscalation=False, readOnlyRootFilesystem=True,
                             capabilities=dict(drop=['ALL'])),
        volumeMounts=[dict(name='tmp', mountPath='/tmp'), dict(name='shm', mountPath='/dev/shm')])
    spec = dict(automountServiceAccountToken=False, enableServiceLinks=False, restartPolicy='Never',
                priorityClassName='lab-batch', terminationGracePeriodSeconds=5,
                runtimeClassName='lab-nvidia-workspace', activeDeadlineSeconds=120,
                nodeSelector={'lab.example/role': 'compute', 'lab.example/pool': 'gpu-standard',
                              'lab.example/gpu-model': 'Tesla-T4', 'kubernetes.io/hostname': node},
                securityContext=dict(runAsNonRoot=True, runAsUser=11002, runAsGroup=11002,
                                     seccompProfile=dict(type='RuntimeDefault')),
                volumes=[dict(name='tmp', emptyDir=dict(sizeLimit='256Mi')),
                         dict(name='shm', emptyDir=dict(medium='Memory', sizeLimit='512Mi'))],
                containers=[container])
    pod = trial.add(stack, 'Pod', 'test-' + node, ns=trial.tag, spec=spec)
    name = pod['metadata']['name']
    print('Running', name, flush=True)
    started = time.monotonic()
    while time.monotonic() - started < 140:
        state = json.loads(trial.kub('-n', trial.tag, 'get', 'pod', name, '-o', 'json'))
        trial.check(state['metadata']['uid'] == pod['metadata']['uid'], 'unexpected Pod')
        if state['status']['phase'] in ('Succeeded', 'Failed'):
            trial.check(state['spec']['nodeName'] == node, 'unexpected placement')
            logs = trial.kub('-n', trial.tag, 'logs', name).decode()
            print(logs[-2500:])
            trial.check(state['status']['phase'] == 'Succeeded' and 'PASS two GPUs' in logs and
                        'GPU 0' in logs and 'GPU 1' in logs, 'DDP did not finish')
            trial.kub('-n', trial.tag, 'delete', 'pod', name, '--timeout=60s')
            return
        time.sleep(1)
    raise RuntimeError('test timeout')


def main():
    trial.check(sys.argv[1:] == ['--verify'] and
                trial.kub('config', 'current-context').decode().strip() == 'kubernetes-admin@lab-gpu-cloud',
                'expected --verify and lab context')
    priority = json.loads(trial.kub('get', 'priorityclass', 'lab-batch', '-o', 'json'))
    trial.check(priority['preemptionPolicy'] == 'Never' and priority['value'] < 0, 'unexpected priority')
    example = source('web/lab-portal/src/examples/train_ddp.py')
    runner = source('services/lab-runtime/internal/training/runner.py')
    with ExitStack() as stack:
        trial.add(stack, 'Namespace', trial.tag, labels={'pod-security.kubernetes.io/enforce': 'restricted'})
        print('Isolated test', trial.tag)
        trial.add(stack, 'NetworkPolicy', 'deny', 'networking.k8s.io/v1', trial.tag,
                  spec=dict(podSelector={}, policyTypes=['Ingress', 'Egress']))
        for node in NODES:
            probe(stack, node, example, runner)
    idle()
    print('PASS isolated DDP on both nodes, no GPU requests left')


if __name__ == '__main__':
    main()

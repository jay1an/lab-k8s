"""Observe one approved job and verify the actual files through Nextcloud."""

from datetime import datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import struct
import subprocess
import time
from zipfile import ZipFile

import exchange_pilot as auth
from qa_dav import RESULTS, ROOT, require, visit
from r71.versions import CURRENT, R282_SOURCE


def sample(run, namespace, job, grant):
    # A short run can end between two controller observations. Capture the
    # live Pod as soon as it runs. Reconcile its node with the confirmed
    # terminal placement in observe_dispatch, even if the API skipped running.
    if job['status'] not in ('starting', 'running') or grant['state'] != 'IN_USE' or 'pod_node' in run.data:
        return
    pods = auth.get('pods', '-n', namespace, '-l', 'lab.example/training-id=' + job['id'])['items']
    for pod in pods:
        labels = pod['metadata']['labels']
        if labels['lab.example/training-phase'] != 'train' or pod['status']['phase'] != 'Running':
            continue
        node = pod['spec']['nodeName']
        require(
            labels['lab.example/owner-id'] == run.data['owner']
            and labels['lab.example/managed-by'] == 'lab-runtime'
            and labels['lab.example/training-id'] == run.data['task'] == job['id']
            and node and job['placement']['node'] == node,
            'unexpected training pod',
        )
        (container,) = pod['spec']['containers']
        for key in ('limits', 'requests'):
            require(int(container['resources'][key]['nvidia.com/gpu']) == run.cards, 'card count')
        start = datetime.fromisoformat(grant['dispatched_at'])
        deadline = datetime.fromisoformat(grant['run_deadline'])
        require(
            grant['uses_consumed'] == 1 and (deadline - start).total_seconds() == 300,
            'not a single five minute dispatch',
        )
        run.save(pod_node=node)
        print('PASS assigned GPU requests and limits', run.cards, 'on', node, 'runtime budget 300 seconds')


def observe_dispatch(run, session, namespace):
    previous = None
    end = time.monotonic() + 480
    while time.monotonic() < end:
        task = run.data['task']
        job = auth.api(session, auth.platform + '/training/jobs/' + task)
        require(job['id'] == task and job['spec'] == run.spec(), 'unexpected task')
        grant = run.grant(session)
        status = (job['status'], grant['state'], grant['uses_consumed'])
        if status != previous:
            print('Task, approval, uses', *status)
            previous = status
        if job.get('finished_at'):
            break
        sample(run, namespace, job, grant)
        time.sleep(0.8)
    require(job['status'] == 'succeeded' and job['exit_code'] == 0, 'task not successful, inspect QA job')
    require(
        grant['state'] in ('EXHAUSTED', 'EXPIRED')
        and grant['uses_consumed'] == 1
        and grant.get('dispatched_at')
        and not grant.get('run_deadline'),
        'grant not consumed',
    )
    hardware = job['placement']
    require(run.data.get('pod_node'), 'live Pod not observed, keep receipt and use a fresh attempt')
    require(
        hardware['confirmed']
        and hardware['node'] == run.data.get('pod_node')
        and hardware['cuda'] == '12.8'
        and hardware['pytorch'] == '2.7.1+cu128'
        and hardware['compute_capability'] == '7.5'
        and hardware['driver_cuda'],
        'final placement or hardware differs from the live sample',
    )
    log = job.get('log_tail', '')
    require('Tesla T4' in log and hardware['driver'] in log, 'missing hardware in log')
    if run.cards == 2:
        require('GPU 0' in log and 'GPU 1' in log, 'missing DDP ranks')
    return job


def observe(run, session, namespace):
    job = observe_dispatch(run, session, namespace)
    hardware = job['placement']
    log = job.get('log_tail', '')
    if job['spec'].get('resume'):
        loss = dict(re.findall(r'epoch (\d+)/40\s+loss=([\d.]+)', log))
        require('已恢复第 20 轮，从第 21 轮继续' in log and float(loss['40']) < float(loss['21']),
                'missing epoch boundary')
        print('PASS restored loss', loss['21'], 'to', loss['40'])
    else:
        loss = dict(re.findall(r'epoch (\d+)/20\s+loss=([\d.]+)', log))
        require(float(loss['20']) < 0.001 * float(loss['1']), 'insufficient convergence')
        print('PASS CUDA', hardware['cuda'], 'driver', hardware['driver'], 'loss', loss['1'], 'to', loss['20'])
    return job


def coefficients(blob):
    # Read just two float32 storages, never deserialize user-controlled pickle.
    require(1024 < len(blob) < 65536, 'unexpected model size')
    with ZipFile(BytesIO(blob)) as z:
        tensors = sorted(
            (item for item in z.infolist() if re.fullmatch(r'[^/]+/data/[01]', item.filename)),
            key=lambda item: item.filename,
        )
        require(len(tensors) == 2 and all(item.file_size == 4 for item in tensors), 'not a linear model')
        slope, offset = [struct.unpack('<f', z.read(item))[0] for item in tensors]
    require(abs(slope - 3) < 0.08 and abs(offset - 2) < 0.02, 'unexpected coefficients')
    return slope, offset


def check_weights(run, job, actor, cloud):
    script = job['spec']['script']
    source = Path('services/lab-runtime/internal/training/examples') / script

    previous = 'weights' in run.data and 'checkpoint' not in run.data
    revision = R282_SOURCE if previous else CURRENT.controller.source
    expected = subprocess.check_output(
        ['git', 'show', revision + ':' + str(source)], cwd=ROOT, timeout=10
    )

    def download(files):
        directory = RESULTS + '/' + job['id']
        require(job['id'] in files.names(RESULTS), 'job missing from Files')
        require(files.names(directory) == {script, 'outputs'}, 'unexpected contents')
        files.confirm(directory + '/' + script, expected)
        output = directory + '/outputs'
        names = files.names(output)
        if not previous:
            require('last.ckpt' in names and job.get('can_resume'), 'missing checkpoint or history eligibility')
            checkpoint = files.call('GET', output + '/last.ckpt', [200]).content
            require(1024 < len(checkpoint) < 65536, 'unexpected linear checkpoint size')
            run.save(checkpoint=dict(path='outputs/last.ckpt', bytes=len(checkpoint),
                                     sha256=sha256(checkpoint).hexdigest()))
            names.remove('last.ckpt')
        (name,) = names
        prefix = 'ddp' if run.cards > 1 else 'linear'
        require(re.fullmatch(prefix + r'-[a-zA-Z0-9_]+\.pt', name), 'unexpected weight filename')
        response = files.call('GET', output + '/' + name, [200])
        slope, offset = coefficients(response.content)
        run.save(weights=sha256(response.content).hexdigest(), weight_name=name,
                 script_sha256=sha256(expected).hexdigest())
        require(not files.exists(directory + '/console.log'), 'unrelated files visible')
        require(not files.exists(directory + '/console-peer.log'), 'peer log visible in results')
        print(
            'PASS original source and',
            len(response.content),
            'weight bytes. Fit',
            round(slope, 4),
            round(offset, 4),
        )

    visit(actor, cloud, download)

"""Check training submissions and the dispatch boundary during a controller switch."""

import json
import sys
import urllib.request
from uuid import uuid4

from . import sources
from .contract_http import post, read, send
from .isolated import ROOT
from .openapi import validate
from .services import CLIENT, get

sys.path.insert(0, str(ROOT / 'scripts/operations'))
from r71.dispatch_guard import hold


def training_job(stack, path, spec=None, key=None):
    template = '/training/jobs' if spec else '/training/jobs/{id}/cancel'
    return post(stack, sources.TRAINER_SESSION, path, 'training', template, 201 if spec else 200, spec, key)


def training_runtime(stack, action, **report):
    return runtime_request(stack, 'training/' + action, **report)


def runtime_request(stack, action, **report):
    request = urllib.request.Request(
        stack.internal_api + '/internal/v1/' + action,
        data=json.dumps(report).encode() if report else b'',
        headers={'Authorization': 'Bearer ' + stack.runtime_token, 'Content-Type': 'application/json'},
        method='POST',
    )
    with CLIENT.open(request, timeout=5) as response:
        return json.load(response)


def check_runtime_switch(stack, location):
    # Hold the actual operator key in our private PostgreSQL. The running
    # Policy must neither allocate the waiting job nor lose it on release.
    db = stack.database
    command = ['psql', '-XqAt', db['LAB_POLICY_TEST_DSN'], '-v', 'ON_ERROR_STOP=1']
    task_id = location.rsplit('/', 1)[-1]
    with hold(command, env=db) as confirm:
        assert training_runtime(stack, 'poll')['items'] == []
        confirm()
        info = read(stack, sources.TRAINER_SESSION, location, 'training', '/training/jobs/{id}')
        assert info['status'] == 'submitted' and not info.get('deadline')
    plan, = training_runtime(stack, 'poll')['items']
    assert plan['id'] == task_id and plan['phase'] == 'prepare'
    # The private fixture has no cluster. Cancel before creating a Job.
    assert training_job(stack, location + '/cancel')['status'] == 'stopping'
    retired = training_runtime(stack, f'jobs/{task_id}/report', phase='prepare', event='retired')
    assert retired['status'] == 'cancelled' and not training_runtime(stack, 'poll')['items']
    print('PASS Runtime switch, deferred dispatch, resume and cancel before Job creation', flush=True)


def exercise_training(stack):
    member = sources.SESSION
    student = sources.TRAINER_SESSION
    unavailable = read(stack, member, '/training/capabilities', 'training')
    assert not unavailable['enabled'] and get(stack.base + '/training/jobs', member)[0] == 404
    caps = read(stack, student, '/training/capabilities', 'training')
    assert caps['enabled'] and caps['profiles'] and 'linear' in caps['examples']
    jobs = '/training/jobs'
    for count, launcher, script in [(1, 'python', 'train.py'), (2, 'torchrun', 'train_ddp.py')]:
        spec = dict(
            project_source='example',
            project='linear',
            script=script,
            launcher=launcher,
            gpu_count=count,
            cpu=1,
            memory_gib=2,
            args=[],
            minutes=5,
        )
        validate('training', 'TrainingSpec', spec)
        key = str(uuid4())
        job = training_job(stack, jobs, spec, key)
        assert job['spec'] == spec and job['status'] == 'submitted'
        assert training_job(stack, jobs, spec, key) == job
        location = jobs + '/' + job['id']
        assert read(stack, student, location, 'training', '/training/jobs/{id}') == job
        assert get(stack.base + location, member)[0] == 404
        if count == 1:
            check_runtime_switch(stack, location)
        else:
            assert training_job(stack, location + '/cancel')['status'] == 'cancelled'
    history = read(stack, student, jobs + '?limit=1', 'training')
    assert len(history['items']) == 1 and history['next_cursor']
    next_page = read(stack, student, jobs + '?limit=1&cursor=' + history['next_cursor'], 'training')
    assert next_page['items'][0]['id'] != job['id'] and next_page['next_cursor'] is None
    print('PASS one/two-card job contracts, replay, owner scope, cancellation and history', flush=True)
    check_data_selection(stack, student, jobs)


def check_data_selection(stack, student, jobs):
    spec = dict(project='projects/单文件.py', script='单文件.py', single_file=True,
                input_source='datasets', input='图像/训练', gpu_count=1, cpu=1, memory_gib=2, args=[], minutes=5)
    validate('training', 'TrainingSpec', spec)
    status, _, _ = send(stack, student, jobs, dict(spec, input_source='models'), str(uuid4()))
    assert status == 403
    for change in (dict(script='other.py'), dict(input='../data'), dict(requirements=True)):
        status, _, _ = send(stack, student, jobs, dict(spec, **change), str(uuid4()))
        assert status == 400
    item = training_job(stack, jobs, spec, str(uuid4()))
    assert item['spec'] == spec
    (preparing,) = training_runtime(stack, 'poll')['items']
    assert preparing['claims'] == ['datasets']
    plan = start_training(stack, preparing)
    assert plan['claims'] == ['datasets'] and plan['spec'] == spec
    training_job(stack, jobs + '/' + item['id'] + '/cancel')
    finish_training(stack, item['id'])
    print('PASS standalone script, NAS authorization and both training phases', flush=True)


def start_training(stack, preparing):
    """Advance a synthetic job to GPU dispatch using only the private Runtime API."""
    assert "tesla-t4-16gb" in runtime_request(stack, "gpu-types/refresh")["types"]
    assert preparing["phase"] == "prepare"
    job_id = preparing["id"]
    endpoint = f"jobs/{job_id}/report"
    task = dict(phase="prepare", job_uid=str(uuid4()))
    training_runtime(stack, endpoint, event="bound", **task)
    task["pod_uid"] = str(uuid4())
    training_runtime(stack, endpoint, event="completed", contract="b" * 64, exit_code=0, **task)
    training_runtime(stack, endpoint, event="retired", **task)
    plans = training_runtime(stack, "poll")["items"]
    if not plans:
        row = read(
            stack, sources.TRAINER_SESSION, "/training/jobs/" + job_id, "training", "/training/jobs/{id}"
        )
        raise AssertionError(f"Expected training start, received {row['status']} ({row.get('reason')})")
    (plan,) = plans
    assert plan["id"] == job_id and plan["status"] == "starting"
    return plan


def finish_training(stack, job_id):
    endpoint = f"jobs/{job_id}/report"
    (stopping,) = training_runtime(stack, "poll")["items"]
    assert stopping["id"] == job_id and stopping["status"] == "stopping"
    retired = training_runtime(stack, endpoint, event="retired", phase="train")
    assert retired["status"] == "cancelled" and not training_runtime(stack, "poll")["items"]

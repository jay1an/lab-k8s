"""Check training submissions and the dispatch boundary during a controller switch."""

import json
import sys
import urllib.request
from uuid import uuid4

from . import sources
from .contract_http import post, read
from .isolated import ROOT
from .openapi import validate
from .services import CLIENT, get

sys.path.insert(0, str(ROOT / 'scripts/operations'))
from r71.dispatch_guard import hold


def training_job(stack, path, spec=None, key=None):
    template = '/training/jobs' if spec else '/training/jobs/{id}/cancel'
    return post(stack, sources.TRAINER_SESSION, path, 'training', template, 201 if spec else 200, spec, key)


def training_runtime(stack, action, **report):
    request = urllib.request.Request(
        stack.internal_api + '/internal/v1/training/' + action,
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

"""Observe independent, idempotent requests and the grant actually approved."""

from datetime import datetime, timedelta, timezone
import subprocess
import sys
from uuid import uuid4

from . import sources
from .contract_http import post, read, send
from .isolated import ROOT
from .openapi import validate

sys.path.insert(0, str(ROOT / 'scripts/operations'))
from policy_summary import READ
from r71 import service_compatibility as rollout
from r71.versions import STATES


def check_move(stack, paired):
    """Run the real read-only rollout queries against the isolated Policy."""

    def query(*args):
        assert args[:-1] == READ
        db = stack.database
        return subprocess.check_output(
            ['psql', '-XqAt', db['LAB_POLICY_TEST_DSN'], '-v', 'ON_ERROR_STOP=1', '-c', args[-1]],
            env=db,
            text=True,
            timeout=10,
        )

    rollout.verify_requests(query)
    try:
        rollout.check_move(query, STATES['r90'], STATES['r88'])
    except RuntimeError as error:
        if not paired or 'paired' not in str(error):
            raise
    else:
        assert not paired, 'rollback must preserve simultaneous pending applications'


def invalid(stack, profile, path, body):
    status, error, _ = send(stack, profile, path, body, str(uuid4()))
    assert status == 400 and error['code'] == 'VALIDATION_FAILED', f'invalid input accepted at {path}'


def partial_approval(stack):
    student = sources.TRAINER_SESSION
    body = dict(
        pool='gpu-standard',
        gpu_tier='standard',
        gpu_scope='training',
        gpu_count=2,
        duration_seconds=7500,
        reason='approval contract',
    )
    validate('public', 'CreateRequest', body)
    key = str(uuid4())
    workspace = {**body, 'gpu_scope': 'tier_extra', 'gpu_count': 1, 'reason': '训练' * 999 + '测试'}
    validate('public', 'CreateRequest', workspace)
    for bad in (' ', '训练' * 1000 + 'A', '\0'):
        invalid(stack, student, '/requests', {**body, 'reason': bad})
    booking = post(stack, student, '/requests', 'public', '/requests', 201, workspace, str(uuid4()))
    assert booking['gpu_scope'] == 'tier_extra'
    pending = post(stack, student, '/requests', 'public', '/requests', 201, body, key)
    assert pending['id'] != booking['id'] and pending['gpu_scope'] == 'training'
    assert booking['reason'] == workspace['reason']
    check_move(stack, paired=True)
    for request, expected in ((workspace, booking), (body, pending)):
        status, existing, headers = send(
            stack, student, '/requests', {**request, 'gpu_count': 1, 'reason': 'changed'}, str(uuid4())
        )
        assert status == 409 and headers['Idempotency-Replayed'] == 'true'
        assert validate('public', '/requests', existing, method='post', status=409) == expected
    status, replay, headers = send(stack, student, '/requests', body, key)
    assert status == 201 and headers['Idempotency-Replayed'] == 'true' and replay == pending
    print('PASS independent pending workspace and training requests, duplicate and replay')
    assert pending['spec']['gpu_standard'] == 2 and pending['status'] == 'PENDING'
    start = datetime.now(timezone.utc).replace(microsecond=0)
    approval = dict(
        valid_from=start.isoformat(),
        valid_until=(start + timedelta(hours=2)).isoformat(),
        gpu_count=1,
        run_seconds=300,
        reason='批准' * 249 + '🖥试',
    )
    validate('public', 'ApproveRequest', approval)
    path = '/admin/requests/{request_id}/approve'
    for reason in ('\t', '审批' * 251):
        invalid(
            stack,
            sources.ADMIN_SESSION,
            path.format(request_id=pending['id']),
            {**approval, 'reason': reason},
        )
    invalid(
        stack,
        sources.ADMIN_SESSION,
        path.format(request_id=booking['id']),
        {
            **approval,
            'run_seconds': 0,
            'gpu_limit_change': {'pool': 'gpu-standard', 'expected': 0, 'desired': 1},
        },
    )
    result = post(
        stack,
        sources.ADMIN_SESSION,
        path.format(request_id=pending['id']),
        'public',
        path,
        200,
        approval,
        str(uuid4()),
    )
    actual = read(stack, student, '/requests/' + pending['id'], 'public', '/requests/{request_id}')
    assert (
        actual == result['request'] and actual['spec'] == pending['spec'] and actual['status'] == 'APPROVED'
    )
    grant = result['grant']
    assert grant['id'] == actual['grant_id'] and grant['run_seconds'] == 300
    assert grant['spec']['max_spec']['gpu_standard'] == 1 and grant['spec']['gpu_scope'] == 'training'
    (stored,) = [g for g in read(stack, student, '/me', 'public')['grants'] if g['id'] == grant['id']]
    assert stored in read(stack, student, '/me/grants', 'public')['items']
    # Compare instants at PostgreSQL precision. The Go response may also contain nanoseconds.
    assert datetime.fromisoformat(stored['created_at']) == datetime.fromisoformat(grant['created_at'])
    assert stored == {**grant, 'created_at': stored['created_at']}
    assert not read(stack, student, '/me/gpu-authorizations', 'storage')['items']
    path = '/requests/{request_id}/cancel'
    for data in (b'{', b'{} {}', b'null', {'reason': None}, {'reason': '超过' * 251}):
        invalid(stack, student, path.format(request_id=booking['id']), data)
    assert read(stack, student, '/requests/' + booking['id'], 'public', '/requests/{request_id}') == booking
    withdrawn = post(
        stack,
        student,
        path.format(request_id=booking['id']),
        'public',
        path,
        200,
        {'reason': '撤回工作区申请'},
        str(uuid4()),
    )
    assert withdrawn['status'] == 'CANCELLED' and withdrawn['id'] == booking['id']
    assert read(stack, student, '/requests/' + pending['id'], 'public', '/requests/{request_id}') == actual
    check_move(stack, paired=False)
    print('PASS rollback blocked only while both requests were pending')
    print('PASS Unicode purpose and decision limits, malformed cancellation preserved pending request')
    print(
        'PASS 125 minutes and two cards requested, five minutes and one training card approved', flush=True
    )

"""Exercise student endpoints on the same loopback stack as the portal client."""

from datetime import datetime, timedelta, timezone
import json
import subprocess
import urllib.error
import urllib.request
from uuid import uuid4

from . import sources
from .home_receipts import exercise_receipts
from .openapi import validate
from .services import CLIENT, Stack, get


def read(stack, profile, path, group, template=None):
    status, body = get(stack.base + path, profile)
    if status != 200:
        raise AssertionError(f'{path} returned HTTP {status}')
    return validate(group, template or path.partition('?')[0], body, method='get')


def post(stack, profile, path, contract, template, status, body=None, key=None):
    headers = {'Coder-Session-Token': profile, 'Content-Type': 'application/json'}
    if key:
        headers['Idempotency-Key'] = key
    message = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(stack.base + path, message, headers, method='POST')
    try:
        response = CLIENT.open(request, timeout=5)
    except urllib.error.HTTPError as error:
        with error:
            detail = json.load(error)
        raise AssertionError(f'{path}: HTTP {error.code} {detail.get("code")}') from None
    with response:
        if response.status != status:
            raise AssertionError(f'{path}: unexpected HTTP {response.status}')
        return validate(contract, template, json.load(response), method='post', status=response.status)


def training_job(stack, path, spec=None, key=None):
    template = '/training/jobs' if spec else '/training/jobs/{id}/cancel'
    return post(stack, sources.TRAINER_SESSION, path, 'training', template, 201 if spec else 200, spec, key)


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
    pending = post(stack, student, '/requests', 'public', '/requests', 201, body, key)
    assert pending['spec']['gpu_standard'] == 2 and pending['status'] == 'PENDING'
    start = datetime.now(timezone.utc).replace(microsecond=0)
    approval = dict(
        valid_from=start.isoformat(),
        valid_until=(start + timedelta(hours=2)).isoformat(),
        gpu_count=1,
        run_seconds=300,
        reason='single card',
    )
    validate('public', 'ApproveRequest', approval)
    path = '/admin/requests/{request_id}/approve'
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
    print(
        'PASS 125 minutes and two cards requested, five minutes and one training card approved', flush=True
    )


def seed_student_volumes(stack):
    # Only the private database created by local.isolated.postgres is used.
    # No runtime or storage worker is started for this synthetic owner.
    for profile in (sources.SESSION, sources.TRAINER_SESSION):
        assert get(stack.base + '/me', profile)[0] == 200
    owner = sources.TRAINER
    statement = f"""
        INSERT INTO workspace_bindings (
            workspace_id,coder_user_id,template_id,template_version_id,namespace,pool_id,
            cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,
            reservation_id,build_id,registered_at,spec_revision
        ) VALUES ('{sources.TRAINER_WS}','{owner}','{uuid4()}','{sources.TEMPLATE_VERSION}',
            'coder-u-{owner}','cpu',2000,4294967296,0,0,0,'{uuid4()}','{sources.BUILD}',now(),1);
        UPDATE subjects SET tier='gpu' WHERE coder_user_id='{owner}';
        UPDATE budgets SET gpu_standard=2 WHERE coder_user_id='{owner}';
        UPDATE homes SET status='READY',initialized=true,hard_limit_bytes=10737418240,
            uid=33001,gid=33001,enforce='longhorn',backend_kind='longhorn',
            volume_name='pvc-{uuid4()}',namespace='coder-u-{owner}',claim='home-{owner.replace('-', '')}',
            storage_class='lab-home-longhorn',csi_driver='driver.longhorn.io'
        WHERE coder_user_id='{owner}';
    """
    db = stack.database
    subprocess.run(
        ['psql', '-Xq', db['LAB_POLICY_TEST_DSN'], '-v', 'ON_ERROR_STOP=1'],
        input=statement,
        env=db,
        text=True,
        check=True,
        timeout=10,
    )


def exercise_extensions(stack: Stack):
    member = sources.SESSION
    admin = sources.ADMIN_SESSION
    student = sources.TRAINER_SESSION
    usage = f'/workspaces/{sources.TRAINER_WS}/usage'
    assert get(stack.base + usage, student)[0] == 404
    seed_student_volumes(stack)
    exercise_receipts(stack.database)
    assert get(stack.base + usage, member)[0] == 404
    runtime = read(stack, student, usage, 'storage', '/workspaces/{workspace_id}/usage')
    assert runtime['spec']['cpu_millicores'] == 2000
    (workspace,) = read(stack, student, '/workspaces', 'resources')['items']
    assert (
        workspace['spec'] == runtime['spec']
        and workspace['template_version_id'] == sources.TEMPLATE_VERSION
    )
    assert read(stack, student, '/me/home', 'public')['quota']['enforce'] == 'longhorn'
    groups = {
        'public': [
            '/meta',
            '/me',
            '/me/usage',
            '/me/grants',
            '/me/home',
            '/pools',
            '/requests',
            '/admin/requests',
            '/admin/grants',
            '/admin/users',
            '/admin/audit',
        ],
        'storage': [
            '/me/ssd',
            '/me/ssd/sync-settings',
            '/me/storage-access',
            '/me/home/backup-settings',
            '/me/home/backups',
            '/me/gpu-authorizations',
            '/admin/ssd/tasks',
            '/admin/exchange',
        ],
        'resources': ['/workspaces', '/resources/snapshot'],
        'members': ['/admin/members'],
        'environments': [
            '/workspace-images',
            '/gpu-types',
            '/environments',
            '/image-requests',
            '/admin/image-requests',
            '/admin/environments',
        ],
        'images': ['/personal-images/capabilities'],
    }
    for group, paths in groups.items():
        for path in paths:
            read(stack, admin if path.startswith('/admin/') else member, path, group)
    for path, group in [
        ('/admin/users/{coder_user_id}', 'public'),
        ('/admin/users/{coder_user_id}/home', 'public'),
        ('/admin/users/{coder_user_id}/ssd', 'storage'),
        ('/admin/users/{coder_user_id}/onboarding', 'members'),
    ]:
        read(stack, admin, path.format(coder_user_id=sources.OWNER), group, path)
    print('PASS member and administrator responses from all seven portal contracts', flush=True)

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
        assert training_job(stack, location + '/cancel')['status'] == 'cancelled'
    history = read(stack, student, jobs + '?limit=1', 'training')
    assert len(history['items']) == 1 and history['next_cursor']
    next_page = read(stack, student, jobs + '?limit=1&cursor=' + history['next_cursor'], 'training')
    assert next_page['items'][0]['id'] != job['id'] and next_page['next_cursor'] is None
    print('PASS one/two-card job contracts, replay, owner scope, cancellation and history', flush=True)
    partial_approval(stack)

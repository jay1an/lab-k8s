"""R79 acceptance helpers, restricted to the one deployment-pinned pilot.

No account argument or general-purpose session export. The private fixture is
kept only while the trial can be resumed. Never print credentials or raw errors.
"""

import contextlib
import fcntl
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import uuid

HERE = Path(__file__).resolve().parent
OPS = HERE.parents[1] / 'operations'
sys.path[:0] = [str(OPS / 'r79'), str(OPS)]
from student_control import STATE, LAB, ROOT, check, context, get, uid
import student_access
import student_cloud
import student_identity
import exchange_pilot as portal
from r71.versions import ACCOUNT_API, ACCOUNT_CONTROLLER

PRIVATE = STATE / 'private' / 'student.json'
ACCEPTED = STATE / 'evidence' / 'accepted.json'
API = portal.platform
NC = portal.nc['NC']
CLOUD = portal.cloud
TEACHER = 'r45-teacher'


def private_file(path, content):
    check(path in (PRIVATE, ACCEPTED))
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as tmp:
        json.dump(content, tmp)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def load_trial():
    context()
    for service, ns, version in [
        ('lab-runtime', 'lab-runtime-system', ACCOUNT_CONTROLLER),
        ('lab-policy', 'lab-policy', ACCOUNT_API),
    ]:
        deployment = get('deployment', service, ns)
        template = deployment['spec']['template']
        check(template['metadata']['annotations'][LAB + 'binary-sha256'] == version.digest)
        check(
            deployment['status'].get('availableReplicas')
            == deployment['status'].get('updatedReplicas')
            == 1
        )
        if service == 'lab-policy':
            student_access.sync_mount(template, True, pilot=True)
    name = student_access.trial(get('secret', student_access.SECRET, 'lab-policy'))
    if PRIVATE.exists():
        check(
            not PRIVATE.is_symlink()
            and PRIVATE.stat().st_uid == os.getuid()
            and not PRIVATE.stat().st_mode & 0o077
        )
        data = json.loads(PRIVATE.read_bytes())
        check(data['username'] == name and uid(data['request_id']))
        return data
    return {'username': name}


def admin():
    (account,) = [a for a, _ in CLOUD['accounts']() if a['username'] == 'r8-admin']
    return portal.login(account)


def directory(session):
    roster = portal.api(session, API + '/admin/members')
    check(roster['enabled'] and roster['services']['advisors_available'])
    return roster


def row(session, data):
    roster = directory(session)
    (account,) = [r for r in roster['items'] if r['username'] == data['username']]
    (plan,) = [s for s in roster['services']['students'] if s['username'] == data['username']]
    check(plan['id'] == account['request_id'] == data['request_id'] and account['role'] == 'student')
    owner = plan.get('coder_user_id')
    check(
        owner == account.get('coder_user_id')
        and (not data.get('coder_user_id') or owner == data['coder_user_id'])
    )
    plan['settings'].setdefault('advisors', [])
    return plan


def show(plan):
    o = plan['observed']
    print(
        'Pilot status',
        plan['revision'],
        plan['stage'],
        plan.get('issue', '-'),
        'work',
        plan['busy'],
        'storage',
        plan['storage_busy'],
        'GPU',
        o['training'],
        'experiment',
        o['exchange'],
        'projects',
        o['projects'],
        'advisor count',
        len(o.get('advisors', [])),
        flush=True,
    )


def write(session, route, values, status):
    check(route.startswith(API + '/admin/student-services/') or route == API + '/admin/members')
    headers = {} if route == API + '/admin/members' else {'Idempotency-Key': str(uuid.uuid4())}
    response = session.post(
        portal.base + route, json=values, headers=headers, timeout=45, allow_redirects=False
    )
    if response.status_code != status:
        issue = (
            response.json().get('details')
            if response.headers.get('Content-Type', '').startswith('application/json')
            else {}
        )
        reason = (issue or {}).get('reason', '')
        print(
            'Unexpected HTTP',
            response.status_code,
            reason if reason and str(reason).isidentifier() else '-',
        )
        raise ValueError('unexpected response')
    return response.json()


def choices(data, gpus=1, exchange=True, projects=True, teacher=True):
    return dict(
        gpus=gpus, exchange=exchange, projects=projects, advisors=[data['advisor']] if teacher else []
    )


def change(session, data, action, *, busy=False, **desired):
    plan = row(session, data)
    route = API + '/admin/student-services/' + plan['id']
    body = dict(username=plan['username'], revision=plan['revision'], action=action)
    if action == 'graduate':
        check(
            plan['busy'] == busy
            and not plan.get('retirement')
            and plan.get('coder_user_id') == data['coder_user_id']
        )
        check(
            busy
            or all(
                data.get(k)
                for k in ('identity', 'advisors', 'gpu', 'exchange', 'projects', 'busy', 'reopened')
            )
        )
        body.update(confirm=data['username'])
    elif action == 'save':
        check(not busy and not plan['busy'] and not plan.get('retirement'))
        body.update(settings=choices(data, **desired))
        if body['settings'] == plan['settings']:
            return
    else:
        check(action == 'retry' and plan['stage'] in ('blocked', 'retry'))
    result = write(session, route, body, 409 if busy else 202)
    after = row(session, data)
    if busy:
        check(
            result['details']['reason'] == 'student_busy'
            and after['revision'] == plan['revision']
            and not after.get('retirement')
        )
    else:
        check(result.get('accepted') and after['revision'] == plan['revision'] + 1)
        if action == 'save':
            check(after['settings'] == body['settings'])
    show(after)


def provision(session, data):
    roster = directory(session)
    (key,) = [a['key'] for a in roster['services']['advisors'] if a['username'] == TEACHER]
    name = data['username']
    api = student_identity.Directory()
    find = '/users?username=' + name + '&exact=true'
    if 'request_id' not in data:
        check(not [r for r in roster['items'] if r['username'] == name] and not api.call('GET', find))
        check(all(user != name for _, user, _ in student_identity.links().values()))
        data.update(
            request_id=str(uuid.uuid4()),
            initial=secrets.token_hex(18),
            password=secrets.token_hex(18),
            advisor=key,
            proof=secrets.token_hex(12),
        )
        private_file(PRIVATE, data)
    check(data['advisor'] == key and not data.get('identity'))
    settings = choices(data, gpus=2)
    request = dict(
        username=name,
        request_id=data['request_id'],
        display_name='账号验收',
        profile='starter',
        role='student',
        password=data['initial'],
        services=settings,
    )
    found = [a for a in roster['items'] if a['username'] == name]
    if not found or found[0]['stage'] == 'incomplete':
        check(not found or found[0]['request_id'] == request['request_id'])
        created = write(session, API + '/admin/members', request, 201)
        check(created['services'] == settings and created['stage'] == 'waiting')
    (person,) = api.call('GET', find)
    sub = uid(person['id'])
    api.check(sub, name, 'student')
    check('UPDATE_PASSWORD' in person['requiredActions'] and data.get('idp_user_id', sub) == sub)
    data.update(idp_user_id=sub)
    private_file(PRIVATE, data)
    plan = row(session, data)
    check(not plan.get('coder_user_id') and not plan.get('retirement'))
    print('PASS one new student with instructor, 10 GiB experiment disk, projects and selected GPU limit')
    change(session, data, 'save', gpus=1)
    check(row(session, data)['settings'] == choices(data))
    print('PASS adjusted from two T4s to one before first login')


def activate(session, data):
    plan = row(session, data)
    sub = data['idp_user_id']
    person = student_identity.Directory().check(sub, data['username'], 'student')
    check(not plan.get('retirement') and not data.get('identity') and plan['settings'] == choices(data))
    if 'UPDATE_PASSWORD' in person['requiredActions']:
        payload = {k: data[k] for k in ('username', 'initial', 'password')}
        payload.update(uid=student_cloud.mapped(sub), student=CLOUD['student'])
        subprocess.run(
            ['node', HERE / 'first.cjs'],
            input=json.dumps(payload),
            text=True,
            timeout=110,
            cwd=ROOT,
            check=True,
        )
    owner, name, privileged = student_identity.links()[sub]
    check(not privileged and name == data['username'])
    data['coder_user_id'] = uid(owner)
    with portal.login(data) as user:
        subject = portal.api(user, API + '/me')
        check(
            subject['subject']['academic_role'] == 'student'
            and not subject['subject']['is_admin']
            and subject['usage']['limits']['gpu_standard'] == 1
        )
        check(
            user.get(portal.base + API + '/admin/members', timeout=15, allow_redirects=False).status_code
            == 403
        )
    profile = portal.nc['login'](data, 1, NC + '/apps/user_oidc/code')
    check(profile['id'] == student_cloud.mapped(sub) and profile['groups'] == [CLOUD['student']])
    data.pop('initial', None)
    data['identity'] = True
    private_file(PRIVATE, data)
    show(row(session, data))
    print('PASS browser and independent Coder, Policy and Cloud first sign-in')


def once(data):
    result = subprocess.run(
        [sys.executable, '-IBu', OPS / 'r79/worker.py', '--once', '--case', uid(data['request_id'])],
        cwd=ROOT,
        timeout=850,
    )
    return result.returncode


def sync(session, data):
    plan = row(session, data)
    show(plan)
    if plan['stage'] == 'blocked':
        check(plan.get('issue') != 'running')
        change(session, data, 'retry')
    if plan['stage'] not in ('ready', 'graduated'):
        code = once(data)
        plan = row(session, data)
        show(plan)
        check(code == 0)
    return plan


@contextlib.contextmanager
def exclusive():
    context()
    with (STATE / 'pilot.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with admin() as session:
            yield session, load_trial()

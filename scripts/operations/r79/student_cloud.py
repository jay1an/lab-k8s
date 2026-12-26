"""Account and advisor operations, separate from any document or file API."""

import hashlib
import ipaddress
import json
import subprocess

from student_control import HERE, KUBE, OPS, check, uid
from student_identity import links

CLOUD = ['exec', '-i', '-n', 'lab-cloud', 'cloud-0', '-c', 'app', '--', 'php', '-r']


# Nextcloud keeps app configuration in APCu for up to three seconds.
CONFIG_PROPAGATION = 4


def php(command, data):
    return subprocess.run(
        [*KUBE, *CLOUD, command], input=json.dumps(data).encode(), capture_output=True, timeout=60
    )


def view(params):
    code = (OPS / 'r76/views.php').read_text().removeprefix('<?php')
    result = php(code, params)
    check(result.returncode != 14, 'occupied')
    check(result.returncode == 0, 'mount', retry=result.returncode in (1, 15, 16, 19))
    return result.stdout.strip().decode()


def idle(addresses, call):
    """Check the service and all backing IPs. No HTTP request or directory access."""
    if addresses:
        check(all(ipaddress.ip_address(ip).version == 4 for ip in addresses))
        program = (OPS / 'dav_connections.php').read_text().removeprefix('<?php')
        count = call(*CLOUD, program, data=json.dumps(addresses).encode())
        check(count.strip() == b'0', 'mount', retry=True)


def mapped(sub):
    return hashlib.sha256(('1_0_' + uid(sub)).encode()).hexdigest()


def operator(ids):
    # Use the same verified archive operator as R46. Do not read an admin password.
    verified = [sub for sub, (_, name, _) in ids.items() if name == 'r8-admin']
    check(len(verified) == 1, 'permission')
    return verified[0]


def cloud(admin, student, action='read', **fields):
    check(action in ('read', 'assign', 'papers', 'retire'))
    body = dict(uid=mapped(student), admin=mapped(admin), action=action, **fields)
    program = (HERE / 'students.php').read_text().removeprefix('<?php')
    result = subprocess.run(
        [*KUBE, 'exec', '-i', '-n', 'lab-cloud', 'cloud-0', '-c', 'app', '--', 'php', '-r', program],
        input=json.dumps(body).encode(),
        capture_output=True,
        timeout=40,
    )
    if result.returncode == 16:
        return {'exists': True, 'active': True, 'waiting_teacher': True}
    check(result.returncode != 15, 'changed')
    check(result.returncode not in (10, 11, 12, 14), 'identity')
    check(result.returncode != 22, 'papers_unavailable', retry=True)
    check(result.returncode == 0, 'advisor', retry=True)
    reply = json.loads(result.stdout)
    if action == 'papers' or 'papers' in reply:
        code = reply.get('papers')
        check(
            code in ('clear', 'papers_review', 'papers_returned', 'papers_failed', 'papers_queued'),
            'papers_unavailable',
        )
        check(code == 'clear', code)
    return reply


def check_papers(job):
    check(job.task.get('retirement') in ('checking', 'retiring'))
    cloud(operator(links()), job.sub, 'papers')


def advisor_key(nc_uid):
    return hashlib.sha256(('lab-advisor-v1:' + nc_uid).encode()).hexdigest()


def resolve(directory, keys):
    if not keys:
        return []
    group = uid(directory.config['teacher'])
    teachers = {}
    for first in range(0, 5000, 50):
        page = directory.call(
            'GET', f'/groups/{group}/members?first={first}&max=50&briefRepresentation=false'
        )
        for person in page:
            nc_uid = mapped(person['id'])
            key = advisor_key(nc_uid)
            if key in keys:
                directory.check(person['id'], person['username'], 'teacher')
                teachers[key] = nc_uid
        if len(page) < 50:
            break
    check(len(keys) == len(teachers) and set(keys) == teachers.keys(), 'advisor')
    return sorted(teachers.values())


def reconcile(job, directory, *, retire=False):
    """Wait for the real federated accounts. Do not create shadow accounts."""
    admin = operator(links())
    before = job.observed.get('advisors', [])
    wanted = [] if retire else job.settings.get('advisors', [])
    status = cloud(admin, job.sub)
    if not status['exists']:
        check(
            not before
            and not job.observed['exchange']
            and not job.observed['projects']
            and not job.task.get('project_view'),
            'identity',
        )
        return 'absent'
    if not status['active']:
        check(retire and not status['advisors'], 'identity')
        return 'disabled'
    desired = resolve(directory, wanted)
    expected = status['advisors']
    if expected != desired:
        check(sorted(before) == sorted(map(advisor_key, expected)), 'changed')
        job.report('renew')
        result = cloud(
            admin,
            job.sub,
            'assign',
            expected=expected,
            desired=desired,
            reason='门户账号管理 · ' + job.user + ' · ' + str(job.key['revision']),
        )
        if result.get('waiting_teacher'):
            return 'teacher'
        check(result.get('advisors') == desired, 'advisor')
    job.observed['advisors'] = wanted
    return 'active'


def disable(job):
    check(job.task.get('retirement') == 'retiring')
    result = cloud(operator(links()), job.sub, 'retire')
    check(not result['exists'] or not result['active'], 'permission')

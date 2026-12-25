"""Graduation is one explicit action after both busy cases and a disk reopen.

Only the private new test account is addressable. No operation removes an
account, a workspace, a volume, a private marker file or a paper.
"""

import json
import re
from types import SimpleNamespace

from trial_account import (
    ACCEPTED,
    API,
    LAB,
    NC,
    PRIVATE,
    change,
    check,
    choices,
    get,
    portal,
    private_file,
    row,
    student_cloud,
    student_identity,
    sync,
    uid,
)
from trial_storage import assert_plan, handles, paths, project, visit
from student_control import kube

CHECKS = (
    'identity',
    'advisors',
    'gpu',
    'exchange',
    'projects',
    'busy',
    'reopened',
    'workspace_busy',
    'graduated',
    'retained',
)


def evidence(data):
    check(all(data.get(k) is True for k in CHECKS))
    from r71.versions import R79_TEMPLATES

    for env in ('cpu', 'code', 'gpu', 'revoked'):
        check(data['templates'][env] == R79_TEMPLATES['lab-gpu-t4' if env == 'gpu' else 'lab-cpu-small'])
    proof = {key: data[key] for key in (*CHECKS, 'username', 'request_id', 'templates')}
    private_file(ACCEPTED, proof)


def marker(data):
    # Check only the tiny generated test file. Do not enumerate user files.
    test = project(data)
    check(re.fullmatch('r79-[a-f0-9]{24}', test))
    php = r"""
    require 'lib/base.php';
    [$uid,$name,$expected]=json_decode(stream_get_contents(STDIN),true,flags:JSON_THROW_ON_ERROR);
    $root=\OCP\Server::get(\OCP\IConfig::class)->getSystemValue('datadirectory');
    if ($root!=='/archive-store/nextcloud-data' || !preg_match('/^[a-f0-9]{64}$/D',$uid)
        || !preg_match('/^r79-[a-f0-9]{24}$/D',$name)) exit(10);
    $path=$root.'/'.$uid.'/files/'.$name.'.txt';
    if (realpath($path)!==$path || filesize($path)!==24 || file_get_contents($path)!==$expected) exit(11);
    echo 'ok';
    """
    payload = json.dumps([student_cloud.mapped(data['idp_user_id']), test, data['proof']]).encode()
    check(
        kube('exec', '-i', '-n', 'lab-cloud', 'cloud-0', '-c', 'app', '--', 'php', '-r', php, data=payload)
        == b'ok'
    )
    print('PASS original personal Cloud marker on NAS')


def disabled(data):
    sub, owner = uid(data['idp_user_id']), uid(data['coder_user_id'])
    directory = student_identity.Directory()
    check(not directory.check(sub, data['username'], 'student', closing=True)['enabled'])
    check(directory.call('GET', '/users/' + sub + '/sessions') == [])
    operator = student_cloud.operator(student_identity.links())
    status = student_cloud.cloud(operator, sub, storage=data['storage_id'])
    check(status['exists'] and not status['active'] and not status['advisors'] and not status['views'])
    coder = student_identity.admission.coder_read('users/' + owner)
    check(coder['id'] == owner and coder['status'] == 'suspended')
    space = student_identity.admission.coder_read('workspaces/' + uid(data['workspace']))
    check(space['owner_id'] == owner and space['latest_build']['status'] == 'stopped')
    for key in ('workspace_code', 'workspace_gpu'):
        work = student_identity.admission.coder_read('workspaces/' + uid(data[key]))
        check(work['owner_id'] == owner and work['latest_build']['status'] == 'stopped')
    print('PASS Keycloak disabled and logged out, Coder suspended, workspace retained, Cloud disabled')


def retained(data):
    ns = 'coder-u-' + uid(data['coder_user_id'])
    info = get('namespace', ns)['metadata']
    check(info['labels'].get(LAB + 'suspended') == 'true')
    annotations = info['annotations']
    check(
        annotations.get(LAB + 'managed-training') == 'false'
        and annotations.get(LAB + 'exchange-phase') == 'revoked'
    )
    check(
        not get('rolebinding', 'lab-training-r58', ns, optional=True)
        and not get('pods', ns=ns, selector=LAB + 'storage-id=' + data['storage_id'])['items']
    )
    check(not get('jobs', ns=ns)['items'])
    for kind, prefix in [('deployment', ''), ('service', ''), ('secret', 'auth-'), ('secret', 'tls-')]:
        check(not get(kind, 'exchange-dav-' + prefix + data['storage_id'], ns, optional=True))
    handles(data)
    marker(data)
    print('PASS no live training or Cloud grant, both volume identities and daily policies retained')


def verify_closed(session, data):
    """Read back the disabled identity, grants and both original volumes."""
    plan = row(session, data)
    check(
        plan['stage'] == plan.get('retirement') == 'graduated'
        and not plan['busy']
        and not plan['storage_busy']
        and not any(plan['observed'].values())
    )
    read = portal.api(session, API + '/admin/users/' + uid(data['coder_user_id']))
    check(read['subject']['status'] == 'suspended' and read['limits']['gpu_standard'] == 0)
    disabled(data)
    retained(data)


def readback():
    """After rollout, allow only the exact retired pilot. Do not update receipts."""
    from trial_account import admin, context, student_access, STATE
    from worker_package import private

    context()
    from release_bundle import k

    student_access.require_acceptance(k, STATE)
    for file in (ACCEPTED, PRIVATE):
        private(file)
    receipt = json.loads(ACCEPTED.read_bytes())
    data = json.loads(PRIVATE.read_bytes())
    check(all(data.get(key) is True for key in CHECKS))
    check(all(receipt[key] == data[key] for key in (*CHECKS, 'request_id', 'username', 'templates')))
    check(not data.get('initial') and not data.get('password') and data['sessions_closed'])
    with admin() as session:
        verify_closed(session, data)
    print('PASS post-release retention check. No trial actions or receipt updates.')


def closed(session, data):
    verify_closed(session, data)
    data.update(graduated=True, retained=True)
    data.pop('password', None)
    data.pop('initial', None)
    private_file(PRIVATE, data)
    evidence(data)
    print('PASS completed and retired the single trial account. No personal data removed.')


def verify_sessions(student, nc, data):
    def reply(session, link, headers=None):
        return session.get(link, timeout=20, allow_redirects=False, headers=headers or {}).status_code

    counts = {}
    for key, path in [('coder', '/api/v2/users/me'), ('portal', API + '/me')]:
        counts[key] = reply(student, portal.base + path)
    counts['cloud'] = reply(nc, NC + '/ocs/v2.php/cloud/user?format=json', {'OCS-APIRequest': 'true'})
    print('Old signed-in sessions', counts)
    if all(code in (401, 403) for code in counts.values()):
        data['sessions_closed'] = True
        private_file(PRIVATE, data)
    return counts


def exercise(session, data):
    check(all(data.get(k) is True for k in CHECKS[:-2]))
    check(all(data['templates'].get(env) for env in ('cpu', 'code', 'gpu', 'revoked')))
    plan = row(session, data)
    if plan.get('retirement') == 'graduated':
        closed(session, data)
        return
    if plan.get('retirement'):
        sync(session, data)
        closed(session, data)
        return
    assert_plan(session, data, choices(data))
    owner = data['coder_user_id']
    student_identity.idle(SimpleNamespace(task=plan, user=data['username']), owner)
    handles(data, active=True)
    marker(data)

    def signed_in(nc, cloud_id):
        paths(nc, cloud_id, choices(data))
        with portal.login(data) as student:
            change(session, data, 'graduate')
            try:
                sync(session, data)
            finally:
                verify_sessions(student, nc, data)

    visit(data, signed_in)
    closed(session, data)

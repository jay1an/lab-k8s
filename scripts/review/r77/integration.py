"""Exercise the real OIDC providers and Policy using only disposable, local services."""
import argparse
from contextlib import contextmanager, nullcontext
from pathlib import Path
import json
import os
import secrets
import signal
import subprocess
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from services import ROOT, REALM, call, free_url, postgres, service, services
from local.isolated import environment
from local.services import POOLS
import authority
import names
import login

PREFIX = '/api/v2/lab/platform'


@contextmanager
def policy(work, db, issuer, api, coder, token, *, student_sync=None):
    me = call(coder, 'GET', '/api/v2/users/me', token=token)
    restricted = call(coder, 'POST', '/api/v2/users/me/keys/tokens', token=token,
                      body=dict(scopes=['user:read'], token_name='review', lifetime=3600_000_000_000))['key']
    config = work/'account'
    config.mkdir(mode=0o700)
    secret = authority.provisioner(api, create=True)
    assert authority.provisioner(api) == secret
    for key, value in {**authority.groups(api), 'client-secret': secret}.items():
        (config/key).write_text(value)
    public = free_url()
    env = dict(environment(), HOME=str(work), LAB_POLICY_DATABASE_URL=db['LAB_POLICY_TEST_DSN'],
               LAB_POLICY_PUBLIC_LISTEN=public[7:], LAB_POLICY_INTERNAL_LISTEN=free_url()[7:],
               LAB_POLICY_CODER_URL=coder, LAB_POLICY_CODER_TOKEN=restricted,
               LAB_POLICY_CSRF_KEY=secrets.token_hex(32), LAB_POLICY_STUDENT_ENROLLMENT='true',
               LAB_POLICY_BOOTSTRAP_ADMIN=me['id'], LAB_POLICY_ALLOWED_ORIGINS=public,
               LAB_POLICY_SERVICE_TOKENS='runtime:'+secrets.token_hex(32),
               LAB_POLICY_MEMBER_DIRECTORY=str(config), LAB_POLICY_MEMBER_TEST_ORIGIN=issuer)
    if student_sync:
        internal, sync_token = student_sync
        env.update(LAB_POLICY_INTERNAL_LISTEN=internal[7:], LAB_POLICY_STUDENT_SYNC_TOKEN=sync_token)
    subprocess.run(['go', 'build', '-o', work/'policy', './cmd/lab-policy'], check=True,
                   cwd=ROOT/'services/lab-policy', env=environment(), timeout=150)
    with service(work, 'policy', [work/'policy'], env, public, PREFIX+'/meta'):
        sql(db, POOLS)
        yield public


def sql(db, statement):
    return subprocess.run(['psql','-XqAt',db['LAB_POLICY_TEST_DSN'],'-v','ON_ERROR_STOP=1'],
                          input=statement, env=db, capture_output=True, text=True, check=True).stdout.strip()


def sign_in(issuer, coder, public, cases):
    env = environment()
    if os.environ.get('LAB_BROWSER_DEPS'):
        env['LAB_BROWSER_DEPS'] = str(Path(os.environ['LAB_BROWSER_DEPS']).resolve())
    subprocess.run(['node', ROOT/'scripts/review/r77/login.cjs'], check=True, timeout=180,
                   input=json.dumps(dict(issuer=issuer, coder=coder, api=public+PREFIX, cases=cases)),
                   text=True, env=env)


def run(include_cloud, portal_dist):
    if portal_dist and not (portal_dist / 'index.html').is_file():
        raise RuntimeError('Expected a local release build of the portal')
    if include_cloud:
        from cloud import cloud_fixture, configure, after_login
    fixture = cloud_fixture() if include_cloud else nullcontext()
    with fixture as cloud, services() as (work, issuer, api, coder, token, owner), postgres() as db:
        if cloud:
            configure(cloud, issuer, api)
        current = login.before(api)
        original_realm = api('GET', REALM)
        login.configure(api, current)
        assert api('GET', REALM) == dict(original_realm, resetPasswordAllowed=False)
        login.restore(api, current)
        assert api('GET', REALM) == original_realm
        login.configure(api, current)
        print('PASS isolated Keycloak login labels, managed identifier and rollback')
        with policy(work, db, issuer, api, coder, token) as public:
            path = PREFIX+'/admin/members'
            def members(method, body=None, status=200, extra=''):
                result = call(public,method,path+extra,body,token=token,expect=(status,))
                assert 'password' not in result and '@' not in json.dumps(result)
                return result
            assert members('GET')['items'] == []
            admin = call(public, 'GET', PREFIX+'/me', token=token)['subject']
            detail = call(public, 'GET', PREFIX+'/admin/users/'+admin['coder_user_id'], token=token)['subject']
            roster, = call(public, 'GET', PREFIX+'/admin/users', token=token)['items']
            assert admin['is_admin'] and detail == admin == roster['subject']
            print('PASS same administrator status in session, roster and details')
            scenarios = []
            registrations = []
            plans = [('student','starter'), ('teacher','none'), ('student','research'), ('student','none')]
            for index, (role, plan) in enumerate(plans):
                name = '2026100299' if index==0 else 'review-'+str(index)
                password = secrets.token_hex(12)
                entry = dict(username=name, role=role, display_name='' if index==0 else '王老师' if index==1 else '林同学',
                             profile=plan, request_id=str(uuid.uuid4()), password=password)
                if portal_dist and index == 0:
                    browser_input = dict(api=public, coder=coder, owner=owner, dist=str(portal_dist.resolve()),
                                         student=dict(username=name, password=password))
                    subprocess.run(['node', ROOT/'scripts/review/r77/submit.cjs'], check=True,
                                   input=json.dumps(browser_input), text=True, env=environment(), timeout=45)
                    created, = members('GET')['items']
                    assert created['stage'] == 'waiting' and created['username'] == name
                    entry['request_id'] = created['request_id']
                else:
                    assert members('POST',entry,201)['stage']=='waiting'
                assert members('POST',dict(entry,password=secrets.token_hex(8)))['replayed']
                assert members('POST',dict(entry,request_id=str(uuid.uuid4())),409)['details']['reason']=='taken'
                if role=='teacher':
                    password = secrets.token_hex(12)
                    assert members('POST',dict(username=name,password=password),200,
                                   '/'+entry['request_id']+'/password')['change_required']
                registrations.append({k: v for k, v in entry.items() if k != 'password'})
                full_name = '@'+name+' 同学' if index == 0 else '王 老师' if index == 1 else '林 同学'
                case = dict(name=name, role=role, profile=plan, display=entry['display_name'], initial=password,
                            fullName=full_name)
                if index == 1:
                    names.correct(members, registrations[index], '李云老师')
                    case.update(display='李云老师', fullName='李云 老师')
                if cloud and index < 2:
                    member, = api('GET', REALM+'/users?exact=true&username='+name)
                    case.update(cloud=cloud.base, subject=member['id'])
                    if index == 0:
                        case.update(marker=secrets.token_hex(16))
                scenarios.append(case)
            assert len(members('GET')['items']) == len(plans)
            assert sql(db, 'SELECT count(*) FROM storage_tasks') == '0'
            print('PASS registration, duplicate prevention, idempotent replay, teacher password reset')
            sign_in(issuer, coder, public, scenarios)
            if cloud:
                after_login(cloud, api)
            records = members('GET')['items']
            assert len(records) == len(plans) and all(item['stage']=='linked' for item in records)
            assert len({item['coder_user_id'] for item in records}) == len(plans)
            # Reset an already-linked student. A new login must reach the
            # same identity and may never submit a second storage task.
            student = scenarios[0]
            linked, = [item for item in records if item['username'] == student['name']]
            def interrupt(enable):
                sql(db, "ALTER TABLE audit_events ADD CONSTRAINT stop_update CHECK(action<>'member.name.updated') NOT VALID"
                    if enable else "ALTER TABLE audit_events DROP CONSTRAINT stop_update")

            names.correct(members, registrations[0], '叶清', interrupted=interrupt)
            student.update(display='叶清', fullName='叶清 同学')
            linked.update(display_name='叶清',name_revision=2)
            password = secrets.token_hex(12)
            assert members('POST', dict(username=student['name'], password=password), 200,
                           '/'+linked['request_id']+'/password')['change_required']
            sign_in(issuer, coder, public, [dict(student, initial=password, expected=linked['coder_user_id'])])
            assert members('GET')['items'] == records
            names.audit(lambda filters: call(public, 'GET', PREFIX + '/admin/audit' + filters, token=token))
            assert sql(db, 'SELECT count(*) FROM student_enrollments') == '2'
            assert sql(db, 'SELECT count(*) FROM storage_tasks') == '2'
            assert sql(db, 'SELECT count(*) FROM member_registrations WHERE linked_at IS NOT NULL') == str(len(plans))
            print('PASS 4 distinct identities, 2 disk tasks, none for teacher or deferred student, stable after reset')


def stop_trial(signum, _frame):
    # Unwind fixtures even when an interrupted runner sends SIGTERM. Some
    # services run in their own session and otherwise outlive the test.
    raise SystemExit(128 + signum)


if __name__=='__main__':
    signal.signal(signal.SIGTERM, stop_trial)
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cloud', action='store_true', help='also enter through local Nextcloud first')
    parser.add_argument('--portal-dist', type=Path, help='submit the first account through a local release build')
    args = parser.parse_args()
    run(args.cloud, args.portal_dist)

"""Exercise the real OIDC providers and Policy using only disposable, local services."""
from contextlib import contextmanager
from pathlib import Path
import json
import os
import secrets
import subprocess
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from services import ROOT, REALM, call, free_url, postgres, service, services
from local.isolated import environment
from local.services import POOLS
import authority
import login

PREFIX = '/api/v2/lab/platform'


@contextmanager
def policy(work, db, issuer, api, coder, token):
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
    subprocess.run(['go', 'build', '-o', work/'policy', './cmd/lab-policy'], check=True,
                   cwd=ROOT/'services/lab-policy', env=environment(), timeout=150)
    with service(work, 'policy', [work/'policy'], env, public, PREFIX+'/meta'):
        sql(db, POOLS)
        yield public


def sql(db, statement):
    return subprocess.run(['psql','-XqAt',db['LAB_POLICY_TEST_DSN'],'-v','ON_ERROR_STOP=1'],
                          input=statement, env=db, capture_output=True, text=True, check=True).stdout.strip()


def run():
    with services() as (work, issuer, api, coder, token, org), postgres() as db:
        current = login.before(api)
        login.configure(api, current)
        login.restore(api, current)
        login.configure(api, current)
        print('PASS isolated Keycloak login labels, managed identifier and rollback')
        with policy(work, db, issuer, api, coder, token) as public:
            path = PREFIX+'/admin/members'
            def members(method, body=None, status=200, extra=''):
                result = call(public,method,path+extra,body,token=token,expect=(status,))
                assert 'password' not in result and '@' not in json.dumps(result)
                return result
            assert members('GET')['items'] == []
            scenarios = []
            for index, (role, plan) in enumerate([('student','starter'), ('teacher','none'), ('student','research')]):
                name = '2026100299' if index==0 else 'review-'+str(index)
                password = secrets.token_hex(12)
                entry = dict(username=name, role=role, display_name='' if index==0 else '王老师' if index==1 else '林同学',
                             profile=plan, request_id=str(uuid.uuid4()), password=password)
                assert members('POST',entry,201)['stage']=='waiting'
                assert members('POST',dict(entry,password=secrets.token_hex(8)))['replayed']
                assert members('POST',dict(entry,request_id=str(uuid.uuid4())),409)['details']['reason']=='taken'
                if role=='teacher':
                    password = secrets.token_hex(12)
                    assert members('POST',dict(username=name,password=password),200,
                                   '/'+entry['request_id']+'/password')['change_required']
                scenarios.append(dict(name=name, role=role, profile=plan, display=entry['display_name'], initial=password))
            assert len(members('GET')['items'])==3
            print('PASS registration, duplicate prevention, idempotent replay, teacher password reset')
            subprocess.run(['node',ROOT/'scripts/review/r77/login.cjs'], check=True, timeout=110,
                           input=json.dumps(dict(issuer=issuer, coder=coder, api=public+PREFIX, cases=scenarios)),
                           text=True, env=environment())
            records = members('GET')['items']
            assert len(records)==3 and all(item['stage']=='linked' for item in records)
            assert len({item['coder_user_id'] for item in records})==3
            assert sql(db, 'SELECT count(*) FROM student_enrollments') == '2'
            assert sql(db, 'SELECT count(*) FROM storage_tasks') == '2'
            assert sql(db, 'SELECT count(*) FROM member_registrations WHERE linked_at IS NOT NULL')=='3'
            print('PASS 3 distinct identities, 2 student enrollment and disk tasks, no teacher disk')


if __name__=='__main__':
    os.umask(0o077)
    run()

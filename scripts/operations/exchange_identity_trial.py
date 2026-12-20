"""Isolated Keycloak and Policy storage integration for the exchange offboarding trial."""
import json
import os
import secrets
import shutil
import subprocess as sp
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import requests

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_trial_web import support, check, ROOT
from exchange_lifecycle import BINDING


def shutdown(proc):
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except sp.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


def identity(stack,work):
    base=ROOT/'target/review-round6-joint/auth5-inputs/unpacked'
    kc=work/'kc'
    shutil.copytree(base/'keycloak-26.8.2',kc,ignore=shutil.ignore_patterns('data','*.log'))
    pw=secrets.token_urlsafe(32)
    port=support.free_port()
    url='http://127.0.0.1:'+str(port)
    proc=sp.Popen([kc/'bin/kc.sh','start-dev','--http-host=127.0.0.1','--http-port='+str(port),
                   '--hostname='+url,'--cache=local'],cwd=kc,stdout=sp.DEVNULL,stderr=sp.DEVNULL,
                  env=dict(PATH='/usr/bin:/bin',HOME=str(work),JAVA_HOME=str(next(base.glob('jdk-*'))),
                           JAVA_OPTS_KC_HEAP='-Xms128m -Xmx512m',KC_BOOTSTRAP_ADMIN_USERNAME='tester',
                           KC_BOOTSTRAP_ADMIN_PASSWORD=pw))
    stack.callback(shutdown,proc)
    s=stack.enter_context(requests.Session())
    s.trust_env=False
    def token():
        r=s.post(url+'/realms/master/protocol/openid-connect/token',timeout=12,
                 data=dict(client_id='admin-cli',grant_type='password',username='tester',password=pw))
        r.raise_for_status()
        s.headers['Authorization']='Bearer '+r.json()['access_token']
    for _ in range(100):
        check(proc.poll() is None,'temporary Keycloak exited')
        try:
            if s.get(url+'/realms/master',timeout=2).status_code==200:
                break
        except requests.RequestException:
            pass
        time.sleep(1)
    token()
    realm=url+'/admin/realms/rehearsal'
    check(s.post(url+'/admin/realms',json=dict(realm='rehearsal',enabled=True),timeout=15).status_code==201,'realm')
    result=s.post(realm+'/users',json=dict(username='learner',enabled=True),timeout=12)
    check(result.status_code==201,'user')
    sub=result.headers['Location'].split('/')[-1]
    endpoint=realm+'/users/'+sub
    def observe(disable=False):
        token()
        if disable:
            check(s.put(endpoint,json=dict(enabled=False),timeout=10).status_code==204,'disable')
            check(s.post(endpoint+'/logout',timeout=10).status_code==204,'logout')
        user=s.get(endpoint,timeout=10).json()
        check(user['id']==sub and user['enabled'] is (not disable),'identity readback')
        return user['enabled']
    check(observe(),'active')
    print('PASS isolated Keycloak realm, synthetic subject')
    return url+'/realms/rehearsal',sub,observe


def policy(stack,work):
    bin=ROOT.parent/'tmp-pg/pg16/usr/lib/postgresql/16/bin'
    pg=work/'pg'
    pgenv=dict(os.environ,LD_LIBRARY_PATH=str(bin.parents[2]/'x86_64-linux-gnu'))
    sp.run([bin/'initdb','-D',pg,'-U','trial','--auth-local=trust','--auth-host=reject','--no-locale','-E','UTF8'],
           env=pgenv,check=True,stdout=sp.DEVNULL)
    sp.run([bin/'pg_ctl','-D',pg,'-l',work/'pg.log','-o',f"-k {work} -c listen_addresses=''","-w","start"],
           env=pgenv,check=True,stdout=sp.DEVNULL)
    stack.callback(sp.run,[bin/'pg_ctl','-D',pg,'-w','-m','fast','stop'],env=pgenv,check=True,stdout=sp.DEVNULL)
    root=ROOT/'services/lab-policy'
    overlay=work/'overlay.json'
    overlay.write_text(json.dumps({'Replace':{str(root/'internal/store/r50_chain_test.go'):
                                              str(ROOT/'scripts/review/r50/chain.go.txt')}}))
    env=dict(os.environ,GOPROXY='off',GOTOOLCHAIN='local',
             LAB_POLICY_TEST_DSN='postgres://trial@/postgres?host='+str(work)+'&sslmode=disable')
    sp.run([ROOT.parent/'tools/go/bin/go','test','-overlay',overlay,'-c','-o',work/'policy','./internal/store'],
           cwd=root,env=env,check=True,timeout=120)
    def sync(issuer,sub,user,claim,handle,active):
        env.update(TRIAL_IDP=issuer,TRIAL_SUB=sub,TRIAL_USER=user,TRIAL_CLAIM=claim,TRIAL_HANDLE=handle,
                   TRIAL_ACTIVE=json.dumps(active),TRIAL_STORAGE=BINDING['storage_id'])
        flag='ready' if active else 'revoked'
        result=sp.run([work/'policy','-test.run=^TestTrialSync$','-test.v'],env=env,cwd=root,
                      capture_output=True,text=True,timeout=30)
        if result.returncode or 'PASS phase '+flag not in result.stdout:
            print(result.stdout[-500:])
            raise RuntimeError('Policy sync failed')
        print('PASS Policy projection',flag)
    return sync


if __name__=='__main__':
    with ExitStack() as stack:
        work=Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='exid-')))
        sync=policy(stack,work)
        issuer,sub,observe=identity(stack,work)
        for disable in (False,True,True):
            sync(issuer,sub,BINDING['coder_uuid'],'00000000-0000-0000-0000-000000000065',
                 'pvc-00000000-0000-0000-0000-000000000065',observe(disable))

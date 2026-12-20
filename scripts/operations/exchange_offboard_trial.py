"""Single-subject offboarding drill. Only disposable Coder, Keycloak, Policy, Cloud and PVC."""
import base64
import json
import secrets
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import requests

sys.path.insert(0,str(Path(__file__).resolve().parent))
import exchange_coder_trial as coder
import exchange_identity_trial as identity
import exchange_pair as pair
import exchange_nc_trial as nc
from exchange_lifecycle import NS, BINDING, cmd, check, get, remove, can, mount, remote
from exchange_trial_web import support
from exchange_revoke import revoke

BUILDER='system:serviceaccount:'+NS+':builder'


def learner(stack,admin,url,cli):
    org=admin.get(url+'/api/v2/organizations',timeout=10).json()[0]['id']
    credentials=dict(email='learner@example.invalid',password=secrets.token_urlsafe(22)+'aA1!')
    response=admin.post(url+'/api/v2/users',json=dict(**credentials,username='learner',
                        organization_ids=[org],login_type='password'),timeout=15)
    check(response.status_code==201,'student create '+str(response.status_code))
    uid=response.json()['id']
    s=stack.enter_context(requests.Session())
    s.trust_env=False
    r=s.post(url+'/api/v2/users/login',json=credentials,timeout=15)
    check(r.status_code==201,'student login '+str(r.status_code))
    s.headers['Coder-Session-Token']=r.json()['session_token']
    check(s.get(url+'/api/v2/users/me',timeout=10).json()['id']==uid,'owner')
    def student(*args):
        cli(*args,session=s.headers['Coder-Session-Token'])
    return s,uid,student,credentials


def cloud(stack,home,pod,service):
    addr=coder.forward(stack,pod['metadata']['name'],8443)
    work=home/'cloud'
    work.mkdir()
    row,other={},{}
    case,occ=nc.setup(stack,work,[row,other],service.ca)
    state=service.state
    plan=json.loads((state/'plan.json').read_text())
    for k in ('host','url'):
        plan['nextcloud'][k]=plan['nextcloud'][k].replace('127.0.0.1:8443',addr)
    (state/'plan.json').write_text(json.dumps(plan))
    result=support.nc.apply_mount(occ,state)
    nc.visible(row,True)
    nc.visible(other,False)
    def code():
        with requests.Session() as client:
            client.trust_env=False
            return client.get('https://'+addr+service.prefix+'/proof.bin',
                              auth=(service.username,service.password),verify=str(service.ca),timeout=4).status_code
    return row,other,occ,result['mount_id'],code


def retire(service,occ,mount_id,code,pod):
    auth=next(v['secret']['secretName'] for v in pod['spec']['volumes'] if v['name']=='auth')
    check(auth=='exchange-dav-auth-'+BINDING['storage_id'],'unexpected DAV secret')
    def publish(data):
        item=get('secret',auth)
        old=json.loads(base64.b64decode(item['data']['auth.json']))
        if old==data:
            return
        check(old['enabled'] and old['generation']+1==data['generation'] and
              all(old[k]==data[k] for k in ('storage_id','nc_uid')),'changed trial secret')
        patch=[dict(op='test',path='/metadata/resourceVersion',value=item['metadata']['resourceVersion']),
               dict(op='replace',path='/data/auth.json',value=base64.b64encode(json.dumps(data).encode()).decode())]
        cmd('patch','secret',auth,'--type=json','--patch-file=/dev/stdin',data=json.dumps(patch).encode())
    def confirmed():
        for _ in range(50):
            if code()==401:
                return True
            time.sleep(2)
        return False
    result=revoke(service.state,1,mount_id,support.ctl,occ,publish,confirmed,delays=(1,))
    check(result['phase']=='complete' and code()==401,'DAV disabled')
    check(not support.nc.verify_mount(occ,service.state)['mount_present'],'still mounted')
    print('PASS old DAV credential 401 and mount removed')
    deployment='exchange-dav-'+BINDING['storage_id']
    remove('deployment',deployment,get('deployment',deployment)['metadata']['uid'])
    cmd('wait','--for=delete','pod/'+pod['metadata']['name'],'--timeout=90s')
    remove('secret',auth,get('secret',auth)['metadata']['uid'])


def stop_workspace(cli,admin,url,workspace_id):
    endpoint=url+'/api/v2/workspaces/'+workspace_id
    def state():
        response=admin.get(endpoint,timeout=10)
        check(response.status_code==200,'workspace state')
        return response.json()['latest_build']['status']
    if state()=='running':
        result=admin.post(endpoint+'/builds',json={'transition':'stop'},timeout=15)
        print('Administrator stop',result.status_code)
        check(result.status_code in (200,201) or state() in ('stopping','stopped'),'administrator stop')
    for _ in range(65):
        if state()=='stopped' and not cmd('get','pod','work','--ignore-not-found','-o','name'):
            return
        time.sleep(1)
    raise RuntimeError('old workspace still present')


def exercise(pod,service,claim):
    with ExitStack() as stack:
        cli,admin,url,home=coder.server(stack)
        coder.template(cli,home)
        s,uid,student,credentials=learner(stack,admin,url,cli)
        print('PASS independent Coder student')
        work=Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='offboard-')))
        sync=identity.policy(stack,work)
        issuer,sub,observe=identity.identity(stack,work)
        pv=get('pvc',claim['name'])['spec']['volumeName']
        def project(disabled):
            sync(issuer,sub,uid,claim['uid'],pv,observe(disabled))
        project(False)
        coder.workspace(student,s,url,'create')
        workspace=s.get(url+'/api/v2/users/me/workspace/exchange',timeout=10).json()
        check(workspace['owner_id']==uid,'different workspace owner')
        row,other,occ,mount_id,code=cloud(stack,home,pod,service)
        proof=secrets.token_bytes(65539)
        remote('work',"import sys;open('/exchange/proof.bin','xb').write(sys.stdin.buffer.read())",proof)
        link=row['path']+'proof.bin'
        check(nc.request(row,'GET',link).content==proof and code()==200,'read initial bytes')
        remote('work',"""import subprocess
subprocess.Popen(['python3','-c', '''import time,os
with open('/exchange/pulse','xb',buffering=0) as f:
    for _ in range(1600):
        f.write(b'x')
        os.fsync(f.fileno())
        time.sleep(.2)'''],start_new_session=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
""")
        def size():
            return int(remote('work',"import os;print(os.stat('/exchange/pulse').st_size)"))
        time.sleep(1)
        first=size()
        time.sleep(.6)
        check(size()>first>0,'writer inactive')
        print('PASS Cloud read and continuous workspace writer')
        project(True)
        role=get('role','builder')
        check(role['rules'][0]['verbs']==['create'],'trial create rule')
        patch=[dict(op='test',path='/metadata/uid',value=role['metadata']['uid']),
               dict(op='remove',path='/rules/0')]
        cmd('patch','role','builder','--type=json','-p',json.dumps(patch))
        can('create','pods',False,BUILDER)
        suspension=admin.put(url+'/api/v2/users/'+uid+'/status/suspend',json={},timeout=15)
        print('Coder suspend by UUID',suspension.status_code)
        check(suspension.status_code==200 and suspension.json()['status']=='suspended','user suspension')
        occ(['user:disable',row['user']])
        stop_workspace(cli,admin,url,workspace['id'])
        remove('rolebinding','builder',get('rolebinding','builder')['metadata']['uid'])
        can('delete','pods/work',False,BUILDER)
        print('PASS suspended, Coder stopped, work pod gone, create/delete revoked')
        old=s.get(url+'/api/v2/users/me',timeout=10).status_code
        restart=s.post(url+'/api/v2/workspaces/'+workspace['id']+'/builds',json={'transition':'start'},timeout=15)
        with requests.Session() as fresh:
            fresh.trust_env=False
            new=fresh.post(url+'/api/v2/users/login',json=credentials,timeout=15).status_code
        cloud_old=nc.request(row,'GET',link).status_code
        print('Old Coder, restart, new login, Cloud old session',old,restart.status_code,new,cloud_old)
        retire(service,occ,mount_id,code,pod)
        project(True)
        nc.visible(other,False)
        check(not cmd('get','pod','work','--ignore-not-found','-o','name'),'work restarted')
        check(get('pvc',claim['name'])['metadata']['uid']==claim['uid'],'lost volume')
        pods=json.loads(cmd('get','pods','-o','json'))['items']
        check(not any(v.get('persistentVolumeClaim',{}).get('claimName')==claim['name']
                      for p in pods for v in p['spec'].get('volumes',[])),'old mount')
        ro=mount(claim,'lab-t4-01','verify',readonly=True)
        check(remote('verify',"import sys;sys.stdout.buffer.write(open('/exchange/proof.bin','rb').read())")==proof,'data loss')
        remote('verify',"""import os,time
p='/exchange/pulse'
n=os.path.getsize(p)
time.sleep(4)
assert os.statvfs(p).f_flag & os.ST_RDONLY and n>0 and os.path.getsize(p)==n""")
        remove('pod','verify',ro)
        check(all(x in (401,403,404) for x in (old,restart.status_code,new,cloud_old)),'session or restart')
        print('PASS no remaining mounts, retained bytes, stopped writer and unaffected Cloud peer')


if __name__=='__main__':
    pair.main(exercise,rotatable=True)

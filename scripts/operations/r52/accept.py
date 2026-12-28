"""Bounded single GPU test on the dedicated R44 identity. Persist only resource IDs."""
import sys,os,time,json,uuid,datetime,subprocess,hashlib,secrets,urllib.parse,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import exchange_workspace as w
import exchange_rollout as r
import exchange_pilot as p
from exchange_release import root,k,get,require

os.umask(0o077)
here=Path(__file__).resolve().parent
file=root/'target/r52-trial.json'
state=json.loads(file.read_text()) if file.exists() else {}
if state.get('deleted') and state.get('revoked') and sys.argv[1:]==['grant']:
    require(state.get('clean') and state.get('restored'),'prior trial has not been verified closed')
    file.rename(file.with_name(state['name']+'-closed.json'))
if not file.exists():
    state=dict(name='r52-'+secrets.token_hex(5))
name=state['name']
owner=w.b['coder_uuid']
template=r.old[r.gpu]['template_id']
version=json.loads(r.marker(r.gpu).read_text())['id']
api=p.api
P=p.platform

def save(**kw):
    state.update(kw)
    tmp=file.with_suffix('.tmp')
    tmp.write_text(json.dumps(state))
    tmp.replace(file)

def post(s,path,data):
    res=s.post(p.base+path,json=data,headers={'Idempotency-Key':str(uuid.uuid4())},timeout=40,allow_redirects=False)
    if res.status_code not in (200,201):
        err=res.json() if 'json' in res.headers.get('Content-Type','') else {}
        print('HTTP',res.status_code,err.get('code'),str(err.get('message',''))[:130],str((err.get('details') or {}).get('reason',''))[:80])
        raise SystemExit('request failed')
    return res.json()

def quota(op,enable):
    path=P+'/admin/users/'+owner
    member=api(op,path)
    current=member['limits']
    if 'limits' not in state:
        require(enable and current['gpu_standard']==0,'baseline')
        save(limits=current)
    before=state['limits']
    after=dict(before,gpu_standard=1)
    require(current in (before,after),'concurrent quota change')
    desired=after if enable else before
    if current!=desired:
        require(member.get("settings_revision"), "quota service needs a settings revision")
        changes = {key: val for key, val in desired.items() if current.get(key) != val}
        res=op.patch(p.base+path+"/settings",json=dict(limits=changes,expected_revision=member['settings_revision'],reason=name),headers={'Idempotency-Key':str(uuid.uuid4())},timeout=15,allow_redirects=False)
        require(res.status_code==200 and res.json()['limits']==desired,'quota HTTP '+str(res.status_code))
    print('R44 GPU ceiling',desired['gpu_standard'])

def grant(s,admin):
    require(api(s,P+'/gpu-types')['tiers']['standard']['available']>=1,'busy')
    if 'request' not in state:
        require(all(row.get('revoked_at') or row.get('state')=='EXPIRED' for row in api(s,P+'/me')['grants']),'unexpected existing grants')
        req=post(s,P+'/requests',dict(pool='gpu-standard',gpu_tier='standard',gpu_count=1,duration_seconds=3600,reason=name))
        require(req['subject_id']==owner and req['spec']['gpu_standard']==1,'request')
        save(request=req['id'])
        print('Requested one T4')
    quota(admin,True)
    if 'grant' not in state:
        now=datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        result=post(admin,P+'/admin/requests/'+state['request']+'/approve',dict(valid_from=now.isoformat(),
            valid_until=(now+datetime.timedelta(hours=1)).isoformat(),reason=name))
        g=result['grant']
        require(g['subject_id']==owner and g['request_id']==state['request'],'approval')
        save(grant=g['id'])
        print('Temporary approval OK')
    print('effective',api(s,P+'/me')['usage']['effective'])

def ws(s):
    item=api(s,'/api/v2/workspaces/'+state['wid'])
    require(item['owner_id']==owner and item['name']==name and item['template_id']==template,'workspace mismatch')
    return item['latest_build']

def create(s):
    require('wid' not in state and 'grant' in state,'unexpected state')
    require(api(s,'/api/v2/templates/'+template)['active_version_id']==version,'version drift')
    opts=dict(cpu='1',memory='2',gpu_count='1',gpu_type_id='tesla-t4-16gb',host='auto',environment='gpu-t4-pytorch-r33')
    item=post(s,'/api/v2/users/'+owner+'/workspaces',dict(template_id=template,name=name,
        rich_parameter_values=[dict(name=a,value=b) for a,b in opts.items()]))
    save(wid=item['id'],build=item['latest_build']['id'])
    print('Created',name)

def status(s):
    b=ws(s)
    print(b['status'],b['job']['status'],b['template_version_id']==version)
    if b['status']=='failed':
        logs=api(s,'/api/v2/workspacebuilds/'+b['id']+'/logs')
        for row in logs:
            msg=row['output']
            if any(word in msg.lower() for word in ['denied','error:','conflict','forbidden','拒绝','失败','权限','额度','not allowed','invalid']):
                if not any(word in msg.lower() for word in ('token','secret','password','authorization')):
                    print(msg[:180])
    print(api(s,P+'/me')['usage']['usage'])
    print(api(s,P+'/gpu-types')['tiers']['standard'])

def main():
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud' and w.a['username']=='r44qaabf396' and re.fullmatch('r52-[0-9a-f]{10}',name),'scope')
    mode=sys.argv[1]
    with p.login(w.a) as s:
        s.headers['X-CSRF-Token']=urllib.parse.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
        if mode in ('grant','close'):
            admin=next(a for a,roles in p.cloud['accounts']() if a['username']=='r8-admin' and 'admin' in roles)
            with p.login(admin) as op:
                (grant if mode=='grant' else close)(s,op)
        elif mode=='create':create(s)
        elif mode=='status':status(s)
        else:run(s,mode)


def terminal(s,command,marker,*,timeout=90):
    require(1 <= timeout <= 300, 'terminal deadline')
    b=ws(s)
    require(b['status']=='running' and b['id']==state['build'] and b['template_version_id']==version,'build')
    agent,=[a for resource in b['resources'] for a in resource.get('agents') or [] if a['status']=='connected']
    query=urllib.parse.urlencode(dict(height='24',width='120',reconnect=str(uuid.uuid4()),command=command))
    cookie='; '.join(c.name+'='+c.value for c in s.cookies if c.domain.lstrip('.') in ('coder.lab.apple1ab.site','lab.apple1ab.site'))
    require('coder_session_token=' in cookie,'no Coder session')
    req=dict(timeout=timeout,cookie=cookie,marker=marker,url='wss://coder.lab.apple1ab.site/api/v2/workspaceagents/'+agent['id']+'/pty?'+query)
    proc=subprocess.run([root.parent/'tools/node/node-v22.20.0-linux-x64/bin/node',here/'terminal.cjs'],
        env=dict(os.environ,R42_WS_MODULE=str(root/'web/lab-portal/node_modules/ws')),input=json.dumps(req),text=True,timeout=timeout+15)
    require(proc.returncode==0,'web terminal failed')

def samples():
    import random
    rng=random.Random(52)
    out=bytearray()
    for _ in range(1280):
        cls=rng.randrange(2)
        pos=rng.randrange(1,7)
        for i in range(64):
            out.append(rng.randrange(70)+180*int((i//8 if cls else i%8)==pos))
        out.append(cls)
    return bytes(out)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def dav(fn):
    cloud=w.cloud
    def inspect(s,user):
        require(user['id']==w.b['nc_uid'],'cloud identity')
        s.headers['requesttoken']=s.get(cloud.web['nc']+'/csrftoken',timeout=15).json()['token']
        s.headers['X-Requested-With']='XMLHttpRequest'
        fn(s,cloud.web['nc']+'/remote.php/dav/files/'+user['id']+'/'+cloud.external.MOUNT_NAME+'/'+name)
    require(cloud.nc['login'](w.a,1,cloud.web['nc']+'/apps/user_oidc/code',inspect) is not None,'OIDC')

def train(s,mode):
    data=samples()
    script=(here/'train.py').read_bytes()
    def action(c,url):
        if mode=='train':
            for ext,content in [('.bin',data),('.py',script)]:
                obj=url+ext
                resp=c.put(obj,data=content,headers={'If-None-Match':'*'},timeout=30,allow_redirects=False)
                require(resp.status_code in (201,412) and c.get(obj,timeout=15,allow_redirects=False).content==content,'upload '+ext)
        print('Running',mode,'through Coder PTY')
        terminal(s,f"cd /exchange && echo '{sha(script)}  {name}.py' | sha256sum -c - && python -B {name}.py {name} {mode} {sha(data)}",'R52_SUCCESS')
        for ext in ('.pt','-'+mode+'.json'):
            for _ in range(6):
                result=c.get(url+ext,timeout=15,allow_redirects=False)
                if result.status_code==200:break
                time.sleep(2)
            require(result.status_code==200,'download '+ext)
            if ext=='.pt':model=sha(result.content)
            else:report=result.json()
        require(report['sha']==model and report['mode']==mode and report['accuracy']>.95,'checkpoint mismatch')
        if mode=='reload':
            require(state['train']['sha']==model and state['train']['accuracy']==report['accuracy'],'persistence')
        print('PASS Cloud download',report)
        save(**{mode:report})
    dav(action)

def run(s,mode):
    if mode in ('train','reload'):train(s,mode)
    elif mode=="clean":clean(s)
    elif mode=='terminal':terminal(s,"printf 'R52_%s\\n' OK",'R52_OK')
    else:control(s,mode)


def pods():
    return get('pods','-n',w.ns,'-l','lab.example/workspace-id='+state['wid'])['items']

def release(s):
    for _ in range(55):
        u=api(s,P+'/me')['usage']
        if not pods() and all(u[row][field]==0 for row in ('usage','reserved') for field in ('workspaces','cpu_millicores','memory_bytes','gpu_standard')):
            print('PASS no workspace pod, usage and reservations zero',api(s,P+'/gpu-types')['tiers']['standard'])
            return
        time.sleep(2)
    raise SystemExit('release pending')

def control(s,mode):
    b=ws(s)
    require(b['id']==state['build'],'changed build')
    if mode=='stop':
        pod,=pods()
        dev,=[c for c in pod['spec']['containers'] if c['name']=='dev']
        require(dev['resources']['limits']['nvidia.com/gpu']=='1','GPU limit')
        print('node',pod['spec']['nodeName'],'mounts',[m['mountPath'] for m in dev['volumeMounts']])
        times=api(s,'/api/v2/workspacebuilds/'+b['id']+'/timings')
        stamp=lambda x:datetime.datetime.fromisoformat(x.replace('Z','+00:00')).timestamp()
        elapsed=round(max(stamp(v['ended_at']) for rows in times.values() for v in rows or [])-stamp(b['created_at']),2)
        save(**{('restart_seconds' if 'reload' in state else 'initial_seconds'):elapsed})
        print('seconds',elapsed)
    require(mode in ('stop','start','delete') and b['status']==('running' if mode=='stop' else 'stopped'),'transition')
    if mode=='start':require(api(s,P+'/gpu-types')['tiers']['standard']['available']>=1,'busy')
    if mode=='delete':require('clean' in state and 'reload' in state,'clean first')
    new=post(s,'/api/v2/workspaces/'+state['wid']+'/builds',dict(transition=mode))
    save(build=new['id'])
    for _ in range(110):
        j=api(s,'/api/v2/workspacebuilds/'+new['id'])
        require(j['job']['status'] not in ('failed','canceled'),'failed '+mode)
        if j['job']['status']=='succeeded':
            if mode=='start' and not any(a['status']=='connected' for r in j['resources'] for a in r.get('agents') or []):
                time.sleep(2)
                continue
            print('PASS',mode)
            if mode!='start':release(s)
            if mode=='delete':save(deleted=True)
            return
        time.sleep(2)
    raise SystemExit('timeout')

def close(s,admin):
    require(state.get('deleted'),'workspace not retired')
    release(s)
    if not state.get('revoked'):
        result=post(admin,P+'/admin/grants/'+state['grant']+'/revoke',dict(reason=name+' complete',stop_running=False))
        require(result['id']==state['grant'] and result['revoked_at'],'grant')
        save(revoked=True)
    quota(admin,False)
    require(api(s,P+'/me')['usage']['limits']==state['limits'],'limits')
    save(restored=True)
    print('PASS approval revoked, original limits restored')


def clean(s):
    require(state['train']['sha']==state['reload']['sha'],'unverified checkpoint')
    digest=state['train']['sha']
    require(re.fullmatch('[a-f0-9]{64}',digest),'digest')
    terminal(s,f"cd /home/r44qaabf396 && echo '{digest}  {name}.pt' | sha256sum -c - && unlink {name}.pt && printf 'R52_%s\\n' CLEAN",'R52_CLEAN')
    def remove(c,url):
        for ext in ('.bin','.py','.pt','-train.json','-reload.json'):
            obj=url+ext
            resp=c.get(obj,timeout=15,allow_redirects=False)
            require(resp.status_code==200,'probe missing')
            if ext.endswith('.json'):
                require(resp.json()==state[ext[1:-5]],'report drift')
            else:
                require(sha(resp.content)=={'.bin':sha(samples()),'.py':sha((here/'train.py').read_bytes()),'.pt':digest}[ext],'probe drift')
            require(c.delete(obj,headers={'If-Match':resp.headers['ETag']},timeout=20,allow_redirects=False).status_code==204,'probe cleanup')
            require(c.get(obj,timeout=15,allow_redirects=False).status_code==404,'probe remains')
        print('PASS test probes removed')
    dav(remove)
    save(clean=True)

if __name__=='__main__':main()

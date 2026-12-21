"""QA only. Seed an offline wheel in the R44 exchange, test real terminal and kernel."""
import hashlib,json,os,secrets,sys,time,urllib.parse,uuid,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'scripts/operations'))
import exchange_workspace as w
import exchange_rollout as r
from exchange_release import require,k

os.umask(0o077)
require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
state=root/'target/r53-state.json'
record=json.loads(state.read_text()) if state.exists() else dict(name='r53-'+secrets.token_hex(6))
name=record['name']
wheel=root.parent/'target-r15s/wheels/mpmath-1.4.1-py3-none-any.whl'
probe=Path(__file__).with_name('probe.py')
digest=lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
require(digest(wheel)=='dc4f0ea2304480d4a9a48a94c1020571558ade522b44a6912efac63a586e140f','wheel drift')

def transfer(remove=False):
    cloud=w.cloud
    def inspect(c,user):
        require(user['id']==w.b['nc_uid'],'Cloud identity')
        c.headers['requesttoken']=c.get(cloud.web['nc']+'/csrftoken',timeout=15).json()['token']
        c.headers['X-Requested-With']='XMLHttpRequest'
        path=cloud.web['nc']+'/remote.php/dav/files/'+user['id']+'/'+cloud.external.MOUNT_NAME+'/'+name
        if not remove:
            require(c.request('MKCOL',path,timeout=15,allow_redirects=False).status_code==201,'folder')
        for source in (wheel,probe):
            obj=path+'/'+source.name
            if not remove:
                require(c.put(obj,data=source.read_bytes(),headers={'If-None-Match':'*'},timeout=20,allow_redirects=False).status_code==201,'upload')
            resp=c.get(obj,timeout=15,allow_redirects=False)
            require(resp.status_code==200 and resp.content==source.read_bytes(),'content')
            if remove:
                require(c.delete(obj,headers={'If-Match':resp.headers['ETag']},timeout=15,allow_redirects=False).status_code==204,'cleanup')
    require(cloud.nc['login'](w.a,1,cloud.web['nc']+'/apps/user_oidc/code',inspect) is not None,'login')

def terminal(s,b,action):
    agent,=[a for resource in b['resources'] for a in resource.get('agents') or [] if a['status']=='connected']
    command=f"cd /exchange/{name} && echo '{digest(probe)}  {probe.name}' | sha256sum -c - && python -B {probe.name} {action} {name} {digest(wheel)}"
    query=urllib.parse.urlencode(dict(height='24',width='120',reconnect=str(uuid.uuid4()),command=command))
    cookie='; '.join(c.name+'='+c.value for c in s.cookies if c.domain.lstrip('.') in ('coder.lab.apple1ab.site','lab.apple1ab.site'))
    req=dict(cookie=cookie,marker='R53_PASS_'+action,url='wss://coder.lab.apple1ab.site/api/v2/workspaceagents/'+agent['id']+'/pty?'+query)
    subprocess.run([root.parent/'tools/node/node-v22.20.0-linux-x64/bin/node',root/'scripts/operations/r52/terminal.cjs'],
        env=dict(os.environ,R42_WS_MODULE=str(root/'web/lab-portal/node_modules/ws')),input=json.dumps(req),text=True,timeout=105,check=True)
    print('PASS',action)

def transition(s,b,mode):
    require(w.read(s)['id']==b['id'],'changed build')
    job=w.api(s,w.route+'/builds',dict(transition=mode))
    record['id']=job['id']
    state.write_text(json.dumps(record))
    for _ in range(150):
        b=w.read(s)
        require(b['id']==job['id'] and b['status']!='failed','build failed or changed')
        if mode=='stop' and b['status']=='stopped' and not w.pods():
            print('PASS stopped')
            return b
        if mode=='start' and b['status']=='running' and any(a['status']=='connected' for resource in b['resources'] for a in resource.get('agents') or []):
            print('PASS started')
            return b
        time.sleep(2)
    raise SystemExit('timeout')

if __name__=='__main__':
    with w.login(w.a) as s:
        s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
        b=w.read(s)
        require(b['template_version_id']==json.loads(r.marker(r.cpu).read_text())['id'],'template')
        mode=sys.argv[1]
        if mode=='seed':
            require(not state.exists() and b['status']=='running','pilot')
            record['id']=b['id']
            record['pod']=w.pods()[0]['metadata']['uid']
            state.write_text(json.dumps(record))
            transfer()
        require(b['id']==record['id'],'changed build')
        if mode=='install':
            terminal(s,b,mode)
            transition(s,b,'stop')
        if mode=='verify':
            if b['status']=='stopped':
                b=transition(s,b,'start')
            require(w.pods()[0]['metadata']['uid']!=record['pod'],'same pod')
            terminal(s,b,'recheck')
            terminal(s,b,'clean')
            transfer(True)
            k('-n',w.ns,'exec',w.pods()[0]['metadata']['name'],'-c','dev','--','rmdir','/exchange/'+name)
            transition(s,b,'stop')
            state.rename(state.with_name(name+'-done.json'))

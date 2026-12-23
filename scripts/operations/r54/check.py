import zlib
import sys,json,time,datetime,urllib.parse,subprocess,os,uuid,base64
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from online import r,w,state,version,pilot,root,require,host
import verify as q
from r52 import accept as g
q.state=state/'transition.json'
g.file=state/'gpu.json'
g.state=json.loads(g.file.read_text()) if g.file.exists() else dict(name='r54-'+uuid.uuid4().hex[:10])
g.name=g.state['name']
def terminal(s,b,mode,gpu):
    probe=(Path(__file__).with_name('probe.py')).read_bytes()
    command='python -B -c "import base64,zlib;exec(zlib.decompress(base64.b64decode(\''+base64.b64encode(zlib.compress(probe)).decode()+'\')))" '+mode+' '+str(int(gpu))
    agent,=[a for resource in b['resources'] for a in resource.get('agents') or [] if a['status']=='connected']
    query=urllib.parse.urlencode(dict(height='24',width='120',reconnect=str(uuid.uuid4()),command=command))
    cookie='; '.join(c.name+'='+c.value for c in s.cookies if c.domain.lstrip('.') in ('coder.lab.apple1ab.site','lab.apple1ab.site'))
    req=dict(cookie=cookie,marker='R54_PASS_'+mode,url='wss://coder.lab.apple1ab.site/api/v2/workspaceagents/'+agent['id']+'/pty?'+query)
    subprocess.run([root.parent/'tools/node/node-v22.20.0-linux-x64/bin/node',root/'scripts/operations/r52/terminal.cjs'],
        env=dict(os.environ,R42_WS_MODULE=str(root/'web/lab-portal/node_modules/ws')),input=json.dumps(req),text=True,timeout=105,check=True)
def test(s,name,mode):
    gpu=name==r.gpu
    read=g.ws if gpu else w.read
    pods=g.pods if gpu else w.pods
    v=version(name)
    f=state/(name+'.json')
    info=json.loads(f.read_text()) if f.exists() else {}
    if mode=='start':
        if gpu:
            require('wid' not in g.state and 'grant' in g.state and w.read(s)['status']=='stopped','GPU scope')
            opts=dict(cpu='1',memory='2',gpu_count='1',gpu_type_id='tesla-t4-16gb',host='auto',environment='gpu-t4-pytorch-r33')
            item=g.post(s,'/api/v2/users/'+g.owner+'/workspaces',dict(template_version_id=v,name=g.name,rich_parameter_values=[dict(name=a,value=b) for a,b in opts.items()]))
            b=item['latest_build']
            g.save(wid=item['id'],build=b['id'])
        else:
            b=w.read(s)
            require(b['status']=='stopped' and b['template_version_id'] in (pilot.version(name),v,*(json.loads(path.read_text())['id'] for path in state.glob('lab-cpu-small-*.json'))) and not pods(),'scope')
            b=w.api(s,w.route+'/builds',dict(transition='start',template_version_id=v))
        info=dict(id=b['id'])
        f.write_text(json.dumps(info))
    if mode=='restart':
        b=read(s)
        require(b['status']=='stopped' and b['template_version_id']==v and b['id']==info['id'],'changed')
        b=w.api(s,'/api/v2/workspaces/'+(g.state['wid'] if gpu else w.wid)+'/builds',dict(transition='start'))
        if gpu:g.save(build=b['id'])
        info['id']=b['id']
        f.write_text(json.dumps(info))
    for _ in range(150):
        b=read(s)
        require(b['id']==info['id'] and b['template_version_id']==v and b['status']!='failed','build drift or failure')
        if b['status']=='running' and any(a['status']=='connected' for res in b['resources'] for a in res.get('agents') or []):break
        time.sleep(2)
    else:raise SystemExit('timeout')
    pod,=pods()
    uid=pod['metadata']['uid']
    if mode in ('install','verify'):
        if mode=='verify':require(info['pod']!=uid,'same pod')
        terminal(s,b,mode,gpu)
        info[mode]=True
        info['pod']=uid
        f.write_text(json.dumps(info))
        print('PASS',mode,name)
    if mode=='stop':
        timings=w.api(s,'/api/v2/workspacebuilds/'+b['id']+'/timings')
        stamp=lambda x:datetime.datetime.fromisoformat(x.replace('Z','+00:00')).timestamp()
        start=stamp(b['created_at'])
        print('timings',[(key,round(max(stamp(i['ended_at']) for i in rows if i.get('ended_at'))-start,2)) for key,rows in timings.items() if rows and any(i.get('ended_at') for i in rows)])
        if gpu:
            g.control(s,'stop')
            info['id']=g.state['build']
        else:info['id']=q.transition(s,b,'stop')['id']
        f.write_text(json.dumps(info))
        if info.get('verify') and info.get('install'):
            (state/(name+'.pass')).write_text(v)
            if gpu:g.save(clean=True,reload=True)
if __name__=='__main__':
    name={'cpu':r.cpu,'gpu':r.gpu}[sys.argv[1]]
    with w.login(w.a) as s:
        s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
        for mode in sys.argv[2:]:
            if mode in ('grant','close','delete'):
                require(name==r.gpu and w.read(s)['status']=='stopped','scope')
                if mode=='delete':g.control(s,mode);continue
                admin=next(a for a,roles in g.p.cloud['accounts']() if a['username']=='r8-admin' and 'admin' in roles)
                with g.p.login(admin) as op:(g.grant if mode=='grant' else g.close)(s,op)
            else:test(s,name,mode)

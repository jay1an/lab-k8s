"""R44 only. One temporary card on an inactive template. Resume by phase."""
import sys,time,json,secrets
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from live import check
from stage import w,r,qa,require,version,k
from r52 import accept as g
require((qa/'cpu-pass').read_text()==version(r.cpu),'CPU gate')
g.file=qa/'gpu.json'
g.state=json.loads(g.file.read_text()) if g.file.exists() else dict(name='r53-'+secrets.token_hex(5))
g.name=g.state['name']
v=version(r.gpu)
def wait(s):
    for _ in range(100):
        b=g.ws(s)
        require(b['id']==g.state['build'] and b['template_version_id']==v,'drift')
        if b['status']=='failed':g.status(s);raise SystemExit('failed')
        if b['status']=='running' and any(a['status']=='connected' for res in b['resources'] for a in res.get('agents') or []):
            pod,=g.pods()
            dev,=[c for c in pod['spec']['containers'] if c['name']=='dev']
            require(dev['resources']['limits']['nvidia.com/gpu']=='1' and any(e['name']=='EXPECTED_GPUS' and e.get('value')=='1' for e in dev['env']),'GPU config')
            print('PASS T4 connected',pod['spec']['nodeName'])
            return b
        time.sleep(2)
    raise SystemExit('timeout')
with w.login(w.a) as s:
    s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
    require(w.read(s)['status']=='stopped' and not w.pods(),'CPU active')
    for mode in sys.argv[1:]:
        if mode in ('grant','close'):
            admin=next(a for a,roles in g.p.cloud['accounts']() if a['username']=='r8-admin' and 'admin' in roles)
            with g.p.login(admin) as op:
                (g.grant if mode=='grant' else g.close)(s,op)
        elif mode=='create':
            require('wid' not in g.state and 'grant' in g.state,'state')
            require(g.api(s,'/api/v2/templates/'+g.template)['active_version_id']==g.version,'active drift')
            opts=dict(cpu='1',memory='2',gpu_count='1',gpu_type_id='tesla-t4-16gb',host='auto',environment='gpu-t4-pytorch-r33')
            item=g.post(s,'/api/v2/users/'+g.owner+'/workspaces',dict(template_version_id=v,name=g.name,
                rich_parameter_values=[dict(name=a,value=b) for a,b in opts.items()]))
            g.save(wid=item['id'],build=item['latest_build']['id'])
            print('Created',g.name)
        elif mode=='upgrade':
            b=g.ws(s)
            require(b['id']==g.state['build'] and b['status']=='stopped' and not g.pods(),'not stopped')
            require(g.api(s,g.P+'/gpu-types')['tiers']['standard']['available']>=1,'busy')
            new=g.post(s,'/api/v2/workspaces/'+g.state['wid']+'/builds',dict(transition='start',template_version_id=v))
            g.save(build=new['id'])
        elif mode=='renew':
            require(g.ws(s)['status']=='stopped' and not g.pods(),'not stopped')
            old,=[x for x in g.api(s,g.P+'/me')['grants'] if x['id']==g.state['grant']]
            require(old['state']=='EXPIRED' and old['request_id']==g.state['request'],'not expired')
            g.save(expired=g.state.pop('grant'),previous_request=g.state.pop('request'))
        elif mode in ('install','recheck'):
            b=wait(s)
            check(s,b,g.pods,'gpu',mode)
            if mode=='recheck':g.save(clean=True,reload=True)
        elif mode=='status':g.status(s)
        elif mode in ('start','stop','delete'):g.control(s,mode)
        else:raise SystemExit('bad mode')

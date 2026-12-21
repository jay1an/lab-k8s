import sys,time,json,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from stage import w,r,qa,require,version,k
v=version(r.cpu)
original=json.loads(r.marker(r.cpu).read_text())['id']
mode=sys.argv[1]
with w.login(w.a) as s:
    s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
    b=w.read(s)
    require(w.api(s,'/api/v2/templates/'+w.old['template_id'])['active_version_id']==original,'active drift')
    if mode=='start':
        require(b['status']=='stopped' and b['template_version_id'] in (original,v) and not w.pods(),'unexpected state')
        params={row['name']:row['value'] for row in w.api(s,'/api/v2/workspacebuilds/'+b['id']+'/parameters')}
        print({a:params.get(a) for a in ['cpu','memory','gpu_count','environment']})
        require(params.get('gpu_count')=='0' and params.get('environment')=='cpu-dev-diagnostics-r26','parameters')
        b=w.api(s,w.route+'/builds',dict(transition='start',template_version_id=v))
        (qa/'cpu-build').write_text(b['id'])
    require(b['id']==(qa/'cpu-build').read_text() and b['template_version_id']==v,'changed')
    for _ in range(90):
        j=w.read(s)
        require(j['id']==b['id'] and j['status']!='failed','build failed/changed')
        if j['status']=='running' and any(a['status']=='connected' for res in j['resources'] for a in res.get('agents') or []):
            print('PASS connected')
            break
        time.sleep(2)
    else: raise SystemExit('timeout')

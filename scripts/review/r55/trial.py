"""Observe and retire only the R44 VS Code trial, never the existing CPU workspace."""
import time,sys,json
from pathlib import Path
root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'scripts/operations/r54'))
from online import w,r,k,version,require
from exchange_pilot import platform
def inventory(s):
    require(w.a['username']=='r44qaabf396' and w.read(s)['status']=='stopped','QA scope')
    items=w.api(s,'/api/v2/workspaces?q=owner:me')['workspaces']
    return [i for i in items if i['name']=='r55-vscode-check']
def finish(s):
    s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
    i,=inventory(s)
    b=i['latest_build']
    require(i['owner_id']==w.b['coder_uuid'] and i['id']!=w.wid and i['template_id']==r.old[r.cpu]['template_id'] and b['template_version_id']==version(r.cpu),'identity or template drift')
    path='/api/v2/workspaces/'+i['id']
    def wait(job):
        for _ in range(150):
            x=w.api(s,'/api/v2/workspacebuilds/'+job['id'])
            require(x['job']['status'] not in ('failed','canceled'),'build failed')
            if x['job']['status']=='succeeded' and (x['transition']!='start' or any(a['status']=='connected' for res in x['resources'] for a in res.get('agents') or [])):return
            time.sleep(2)
        raise SystemExit('timeout')
    if b['transition']=='start':
        wait(b)
        params={p['name']:p['value'] for p in w.api(s,'/api/v2/workspacebuilds/'+b['id']+'/parameters')}
        require(params==dict(cpu='1',memory='2',gpu_count='0',host='auto',environment='cpu-vscode-web-v4-145-2'),'parameter mismatch')
        pod,=json.loads(k('-n',w.ns,'get','pods','-l','lab.example/workspace-id='+i['id'],'-o','json'))['items']
        dev,=[c for c in pod['spec']['containers'] if c['name']=='dev']
        require(dev['image']=='lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab','image mismatch')
        print('PASS VS Code image, params, connected')
        require(w.api(s,path)['latest_build']['id']==b['id'],'changed')
        b=w.api(s,path+'/builds',dict(transition='stop'))
    require(b['transition']=='stop','expected stop')
    wait(b)
    require(w.api(s,path)['latest_build']['id']==b['id'],'changed')
    wait(w.api(s,path+'/builds',dict(transition='delete')))
    for _ in range(35):
        usage=w.api(s,platform+'/me')['usage']
        if not inventory(s) and all(usage[key]['workspaces']==0 for key in ('reserved','usage')):
            print('PASS retired and released')
            return
        time.sleep(2)
    raise SystemExit('release pending')
if __name__=='__main__':
    with w.login(w.a) as s:finish(s)

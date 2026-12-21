"""Update existing enrolled workspaces through Coder, retaining power state."""
import json,sys,time,uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from online import w,r,state,version,owners,require,k
import exchange_pilot as p
live='bed3deb4-e618-4b2b-86f4-5e4022e4d9aa'
def params(s,b):
    rows=p.api(s,'/api/v2/workspacebuilds/'+b['id']+'/parameters')
    values={v['name']:v['value'] for v in rows}
    require(values.pop('scratch_gib','0')=='0','scratch in use')
    return values

def do(s,i,action,v):
    path='/api/v2/workspaces/'+i['id']
    require(p.api(s,path)['latest_build']['id']==i['latest_build']['id'],'concurrent change')
    resp=s.post(p.base+path+'/builds',json=dict(template_version_id=v,transition=action),timeout=40,allow_redirects=False)
    if resp.status_code!=201:
        print(resp.status_code,resp.json().get('message','')[:140])
        raise SystemExit('build rejected')
    job=resp.json()
    for _ in range(180):
        item=p.api(s,path)
        b=item['latest_build']
        require(b['id']==job['id'] and b['template_version_id']==v,'version drift')
        if b['status'] in ('failed','canceled'):
            print(i['name'],b['job'].get('error','')[:120])
            raise SystemExit('build failed')
        if action=='stop' and b['status']=='stopped':return item
        if action=='start' and b['status']=='running' and any(a['status']=='connected' for res in b['resources'] for a in res.get('agents') or []):return item
        time.sleep(2)
    raise SystemExit('timeout')

def inspect(s,i,owner,mode):
    n=i['template_name']
    b=i['latest_build']
    require(n in r.pins and i['owner_id']==owner and i['template_id']==r.old[n]['template_id'],'identity')
    v=version(n)
    require(p.api(s,'/api/v2/templates/'+i['template_id'])['active_version_id']==v,'active version')
    if b['template_version_id']==v and not i['outdated']:
        print('current',i['name'],b['status'])
        return
    if mode=='audit' or i['id']==live:
        print('outdated',i['name'],b['status'])
        return
    require(b['status'] in ('stopped','failed') and not i.get('dormant_at'),'unexpected state')
    require(all(x['type']=='terraform_data' for x in b.get('resources') or []),'unexpected resource')
    old=params(s,b)
    result=do(s,i,'stop',v)
    require(not result['outdated'] and params(s,result['latest_build'])==old,'settings drift')
    print('PASS',i['name'],b['status'],'to stopped')

if __name__=='__main__':
    mode=sys.argv[1]
    require(mode in ('audit','one','idle'),'mode')
    for a,roles in p.cloud['accounts']():
        if a['username'] not in ('r22a','r22b') or (mode=='one' and a['username']!='r22b'):continue
        require(a['coder_user_id'] in owners[1:] and roles=={p.cloud['student']},'scope')
        with p.login(a) as s:
            s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
            x=p.api(s,'/api/v2/workspaces?q=owner:me')
            require(x['count']==len(x['workspaces']),'incomplete list')
            for i in x['workspaces']:
                if mode=='one' and i['id']!='cf2f15ee-188d-4403-89c8-5fd185e9aad0':continue
                inspect(s,i,a['coder_user_id'],mode)

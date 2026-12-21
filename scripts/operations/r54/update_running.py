"""Rotate only the idle R22a CPU build; check the public package metadata without installing."""
import sys,json,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from upgrade import w,r,version,require,live,state,owners,params,p,k,do
from check import terminal

ns='coder-u-'+owners[1]
def home():
    pvc=json.loads(k('-n',ns,'get','pvc','home-'+owners[1].replace('-',''),'-o','json'))
    require(pvc['status']['phase']=='Bound','Home')
    return [pvc['metadata']['uid'],pvc['spec']['volumeName']]
def pods():
    return json.loads(k('-n',ns,'get','pods','-l','lab.example/workspace-id='+live,'-o','json'))['items']
def run(s,mode):
    path='/api/v2/workspaces/'+live
    i=p.api(s,path)
    v=version(r.cpu)
    require(i['owner_id']==owners[1] and i['template_id']==r.old[r.cpu]['template_id'] and
            p.api(s,'/api/v2/templates/'+i['template_id'])['active_version_id']==v,'target')
    b=i['latest_build']
    f=state/'running-update.json'
    if mode=='update':
        require(b['status']=='running' and i['outdated'] and not f.exists(),'not original')
        pod,=pods()
        require(not pod['metadata'].get('deletionTimestamp'),'pod changed')
        k('-n',ns,'exec',pod['metadata']['name'],'-c','dev','--','python3','-IB','-c','''import os
for i in os.listdir('/proc'):
 if i.isdigit() and int(i)!=os.getpid():
  cmd=open('/proc/'+i+'/cmdline','rb').read().split(b'\\0')
  assert {b'tini':b'tini',b'coder':b'agent',b'python':b'jupyterlab',b'node':b'code-server'}[os.path.basename(cmd[0])] in b' '.join(cmd)
assert not os.path.isdir('/work') or not os.listdir('/work')
''')
        before=params(s,b)
        require(before==dict(cpu='2',memory='4',gpu_count='0',host='auto',environment='cpu-dev-diagnostics-r26'),'params')
        f.write_text(json.dumps(dict(home=home(),params=before,original=b['template_version_id'],uid=pod['metadata']['uid'])))
        i=do(s,i,'stop',v)
        print('PASS stopped on R54')
    previous=json.loads(f.read_text())
    require(home()==previous['home'] and params(s,i['latest_build'])==previous['params'],'Home or parameters')
    if mode in ('update','resume'):
        require(i['latest_build']['status']=='stopped' and i['latest_build']['template_version_id']==v,'resume guard')
        for _ in range(60):
            usage=p.api(s,p.platform+'/me')['usage']
            if not pods() and all(usage[t]['workspaces']==0 for t in ('usage','reserved')):break
            time.sleep(2)
        else:raise SystemExit('release pending')
        i=do(s,i,'start',v)
    b=i['latest_build']
    require(b['status']=='running' and not i['outdated'] and b['template_version_id']==v,'running')
    pod,=pods()
    require(pod['metadata']['uid']!=previous['uid'] and home()==previous['home'] and params(s,b)==previous['params'],'drift')
    print('PASS new pod, unchanged Home and parameters')
    terminal(s,b,'metadata',False)

if __name__=='__main__':
    require(sys.argv[1:] in (['update'],['resume'],['check']),'mode')
    account,=[a for a,roles in p.cloud['accounts']() if a['username']=='r22a' and a['coder_user_id']==owners[1] and roles=={p.cloud['student']}]
    with p.login(account) as s:
        s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
        run(s,sys.argv[1])

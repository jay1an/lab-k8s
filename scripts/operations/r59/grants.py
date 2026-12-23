"""Verify status-filtered cursor paging for the current QA roles during the R59 Policy release."""
from pathlib import Path
import subprocess
import sys

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import daily
from services import k,p,require,policy
from daily import svc

revision='e18057bd229699a09bfc18e57289effcf64b658a'
digest='7e2ac505ebfe7870763836d89cbc6534ed74c066cd843c10e56f1821b77116bc'


def verify_grants():
    student,=[a for a,_ in p.identity.cloud['accounts']() if a['username']=='r22b']
    admin,=[a for a,_ in p.identity.cloud['accounts']() if a['username']=='r8-admin']
    for actor in [student,admin]:
        with svc.tpl.w.login(actor) as client:
            path=p.platform+('/me/grants?' if actor==student else '/admin/grants?subject_id='+student['coder_user_id']+'&')
            all_grants=p.identity.api(client,path+'limit=200')['items']
            require(2<=len(all_grants)<=80 and all(i['subject_id']==student['coder_user_id'] for i in all_grants),'owner mismatch or unexpected fixture size')
            for state in ('ACTIVE','EXPIRED','REVOKED'):
                expected=[i['id'] for i in all_grants if i['state']==state]
                cursor,seen=None,[]
                for _ in range(len(expected)+1):
                    res=client.get(p.identity.base+path,params=dict(limit=1,state=state,cursor=cursor),
                        timeout=10,allow_redirects=False)
                    require(res.status_code==200 and 'no-store' in res.headers.get('Cache-Control',''),'grant status or cache policy')
                    page=res.json()
                    require(len(page['items'])<=1 and all(i['state']==state for i in page['items']),'state mismatch')
                    seen.extend(i['id'] for i in page['items'])
                    cursor=page['next_cursor']
                    if not cursor:
                        break
                require(not cursor and seen==expected,'incorrect page boundary')
                print('PASS filtered grant pages',actor['username'],state,len(seen))


def verify():
    svc.gateway_ready(digest)
    verify_grants()
    svc.health(True)
    daily.storage.verify_storage()
    daily.verify_home({s['Target']['OwnerID']:s['Want'] for s in daily.daily_read.targets()})


def run(mode):
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    if mode=='--verify':
        return verify()
    bundle,before,after,installed=svc.prepare(policy,revision,previous=daily.digests[policy],digest=digest)
    if installed==digest:
        return verify()
    require(before['spec']['containers'][0]['env']==after['spec']['containers'][0]['env'],'unexpected config')
    bundle.install(dry=mode=='--check')
    svc.deploy(policy,policy,before,after,verify,dry=True)
    if mode!='--check':
        svc.smoke(policy,bundle,after)
    if mode=='--release':
        subprocess.run([sys.executable,'-IB',here.parent/'platform-backup/check.py'],check=True)
        svc.deploy(policy,policy,before,after,verify)


if __name__=='__main__':
    require(len(sys.argv)==2 and sys.argv[1] in ('--check','--release','--stage','--verify'),'mode')
    run(sys.argv[1])

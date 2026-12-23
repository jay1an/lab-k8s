"""Only update Policy's read-only self-service projection. Use the R58 installer and rollback."""
from pathlib import Path
import subprocess
import sys
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'r58'))
import services as svc
from services import policy, p, tpl, require, k

revision='6ffa0b300229d88f6f77f33b57872ce9f5ac1c21'
digest='02118d70cc06d5c1beb50d2f8465323e1d78ba8f1057e1a36092b74af4baf80b'


def verify_storage():
    others=[a for a,_ in p.identity.cloud['accounts']() if a['username'] in ('r22a','r22b','r8-admin')]
    require(len(others)==3,'accounts')
    for a in [tpl.w.a]+others:
        username=a['username']
        exchange=a['coder_user_id'] in svc.members
        volume=username in ('r22a','r22b')
        with tpl.w.login(a) as client:
            r=client.get(p.identity.base+p.platform+'/me/storage-access',timeout=10,allow_redirects=False)
            require(r.status_code==200 and 'no-store' in r.headers.get('Cache-Control',''),'storage status or cache policy')
            require(r.json()==dict(exchange_bytes=10737418240 if exchange else 0,datasets=volume,models=volume),
                    'storage assignment drift for '+username)
            print('PASS',username,'exchange',exchange,'workspace libraries',volume)


def verify():
    svc.gateway_ready(digest)
    verify_storage()
    svc.health(True)
    svc.catalogs()


def run(mode):
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    require(svc.configured(policy)==svc.members,'training owners')
    if mode=='--verify':
        verify()
        return
    pack,before,after,installed=svc.prepare(policy,revision,previous=svc.binaries[policy],digest=digest)
    if installed==digest:
        verify()
        return
    require(before['spec']['containers'][0]['env']==after['spec']['containers'][0]['env'],'config drift')
    pack.install(dry=mode=='--check')
    svc.deploy(policy,policy,before,after,verify,dry=True)
    if mode=='--check':
        return
    svc.smoke(policy,pack,after)
    if mode=='--release':
        subprocess.run([sys.executable,'-IB',here.parent/'platform-backup/check.py'],check=True)
        svc.health(True)
        svc.deploy(policy,policy,before,after,verify)


if __name__=='__main__':
    require(len(sys.argv)==2 and sys.argv[1] in ('--check','--stage','--release','--verify'),'mode')
    run(sys.argv[1])

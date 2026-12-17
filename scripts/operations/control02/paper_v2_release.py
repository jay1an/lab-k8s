"""Install the reviewed apps on the existing 02 volume. No database replacement."""
import base64
import hashlib
import json
from pathlib import Path
import runpy
import socket
import subprocess
import sys

here = Path(__file__).resolve().parent
roll = runpy.run_path(str(here/'paper_v2_rollout.py'))
r, app, check = (roll[n] for n in ('r','app','check'))
v = runpy.run_path(str(here.parent/'nextcloud-library-verify.py'))
pilot, nc = v['pilot'], v['nc']
group = r['settings']['admin_group']
papers = 'lab_papers'


def occ(*args):
    return app('php','occ',*args)


def identities():
    accounts = list(v['accounts']())
    qa = json.loads(pilot['ACCOUNT'].read_text())
    check(qa['username']==pilot['PILOT_NAME'],'QA mismatch')
    return accounts+[(qa,{v['student']})]


def uid(account):
    return pilot['mapped'](1,account['idp_user_id'])


def verify():
    for host in ('cloud','idp','coder'):
        check(socket.gethostbyname(host+'.lab.apple1ab.site')=='192.168.1.206','DNS changed')
    for account, roles in identities():
        admin = 'admin' in roles
        def inspect(s,user):
            check(user['id']==uid(account) and set(user['groups'])==roles|({group} if admin else set()),
                  'role mismatch '+account['username'])
            def get(path):
                return s.get(nc+'/apps/'+path,timeout=20,allow_redirects=False)
            page=get('lab_papers/')
            check(page.status_code==200 and 'lab-papers-r46' in page.text,'workspace missing')
            me=get('lab_papers/api/v2/me')
            check(me.status_code==200,'profile unavailable')
            data=me.json()['data']
            p=data['profile']
            student=v['student'] in roles
            check(p['uid']==uid(account) and p['active'] and p['named'] and
                  p['student']==student and p['teacher']==(v['teacher'] in roles) and
                  p['admin']==admin and data['capabilities']['export']==admin,'R46 role mismatch')
            check(get('lab_papers/legacy').status_code==200,'legacy view unavailable')
            link=get('portal_link/')
            check(link.status_code in (302,303) and link.headers['Location']=='https://coder.lab.apple1ab.site/lab/',
                  'bad return link')
            print('PASS',account['username'],'R46, roles, legacy and portal, advisors',len(data['advisors']),flush=True)
        check(pilot['login'](account,1,nc+'/apps/user_oidc/code',inspect) is not None,'login failed')


# Use a same-filesystem rename exchange and retain the original four-file app.
script = """
import base64, ctypes, hashlib, json, os, sys
from pathlib import Path
root=Path('/var/www/html/custom_apps')
old=root/'lab_papers'
new=root/'.r46-switch-c9e27de6'/'papers'
link=root/'portal_link'
temp=root/'.r46-switch-c9e27de6'/'portal'
def guard(cond):
    if not cond: raise RuntimeError('app filesystem mismatch')
def hashes(folder):
    guard(folder.resolve()==folder and not any(f.is_symlink() for f in folder.rglob('*')))
    return {str(f.relative_to(folder)):hashlib.sha256(f.read_bytes()).hexdigest() for f in folder.rglob('*') if f.is_file()}
def exchange():
    fn=ctypes.CDLL(None,use_errno=True).renameat2
    if fn(-100,bytes(new),-100,bytes(old),2)!=0: raise OSError(ctypes.get_errno(),'exchange')
info=json.load(sys.stdin)
if sys.argv[1]=='stage':
    guard(not os.path.lexists(new.parent) and hashes(old)==info['old'] and not any(os.path.lexists(p) for p in [new,temp,link]))
    for path, content in info['files'].items():
        name, rel=path.split('/',1)
        folder={'lab_papers':new,'portal_link':temp}[name]
        dst=folder/rel
        guard(dst.resolve()==dst and folder in dst.parents)
        dst.parent.mkdir(mode=0o750,exist_ok=True,parents=True)
        with dst.open('xb') as out: out.write(base64.b64decode(content))
    guard(hashes(new)==info['papers'] and hashes(temp)==info['link'])
elif sys.argv[1]=='switch':
    guard(hashes(old)==info['old'] and hashes(new)==info['papers'] and hashes(temp)==info['link'] and not os.path.lexists(link))
    temp.rename(link)
    exchange()
elif sys.argv[1]=='restore':
    if hashes(old)==info['papers'] and hashes(new)==info['old']: exchange()
    guard(hashes(old)==info['old'])
    if link.exists() and hashes(link)==info['link'] and not temp.exists(): link.rename(temp)
else: raise ValueError()
"""


def files(action):
    payload={'old':r['old'],'files':{},'papers':{},'link':{}}
    for src, path in r['probe']['apps']():
        name,rel=path.split('/',1)
        content=src.read_bytes()
        check(content==subprocess.check_output(['git','show','c9e27de6:'+str(src.relative_to(r['probe']['root']))],
                                               cwd=r['probe']['root']),'unreviewed code')
        payload['files'][path]=base64.b64encode(content).decode()
        payload['papers' if name==papers else 'link'][rel]=hashlib.sha256(content).hexdigest()
    subprocess.run(['kubectl','-n','lab-cloud','exec','-i','cloud-0','-c','app','--',
                    '/usr/bin/python3','-IB','-c',script,action],input=json.dumps(payload).encode(),check=True)


def release():
    roll['guard']()
    roll['healthy']()
    roll['mount']['inspect']('cloud-0','app')
    admin,=[a for a,roles in identities() if 'admin' in roles and a['username']=='r8-admin']
    user=uid(admin)
    check('admin' in json.loads(occ('user:info',user,'--output=json'))['groups'],'wrong administrator')
    existing=json.loads(occ('group:list','--output=json'))
    check(group not in existing,'unexpected admin group')
    check(occ('config:app:get',papers,'enabled')=='yes','expected R45')
    files('stage')
    print('PASS candidate and R45 baseline hashes',flush=True)
    occ('group:add',group)
    occ('group:adduser',group,user)
    for key, value in {**r['settings'],'v2_enabled':'false'}.items():
        occ('config:app:set',papers,key,'--value='+value)
    try:
        occ('app:disable',papers)
        files('switch')
        occ('app:enable',papers)
        occ('app:enable','portal_link')
        occ('config:app:set',papers,'v2_enabled','--value=true')
        check(occ('config:app:get',papers,'v2_enabled')=='true','failed activation')
    except BaseException:
        occ('config:app:set',papers,'v2_enabled','--value=false')
        for name in ('portal_link',papers):
            if name in json.loads(occ('app:list','--output=json'))['enabled']:
                occ('app:disable',name)
        files('restore')
        occ('app:enable',papers)
        raise
    print('R46 enabled; checking identities',flush=True)
    verify()


if __name__=='__main__':
    {'--apply':release,'--verify':verify}[sys.argv[1]]()

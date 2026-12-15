"""Real identities, read-only paper authorization check through current lab DNS."""
from pathlib import Path
import runpy
import socket
import sys

here=Path(__file__).resolve().parent
v=runpy.run_path(str(here.parent/'nextcloud-library-verify.py'))
pilot=v['pilot']
nc=v['nc']
check=v['check']


def verify(enabled):
    for host in ['cloud','idp']:
        check(socket.gethostbyname(host+'.lab.apple1ab.site')=='192.168.1.206','unexpected DNS')
    for account,roles in v['accounts']():
        def inspect(s,user):
            check(user['id']==pilot['mapped'](1,account['idp_user_id']) and set(user['groups'])==roles,
                  'unexpected user')
            r=s.get(nc+'/apps/lab_papers/',allow_redirects=False,timeout=20)
            if enabled:
                check(r.status_code==200 and '论文归档' in r.text and '毕业论文' not in r.text,'paper page missing')
                check(('name="attachment"' in r.text)==(v['student'] in roles),'wrong submission access')
            else:
                check(r.status_code in (403,404),'staged paper route exposed')
            print(account['username'],'paper route',r.status_code,flush=True)
        check(pilot['login'](account,1,nc+'/apps/user_oidc/code',inspect) is not None,'login failed')


if __name__=='__main__':
    check(sys.argv[1:] in (['--staged'],['--live']),'select --staged or --live')
    verify(sys.argv[1]=='--live')

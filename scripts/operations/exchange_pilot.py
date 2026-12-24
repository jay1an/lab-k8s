"""Single R44 acceptance identity only. No password, session or credential output."""
import html
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import sys
from urllib.parse import urljoin

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_gate import pilot, get, require, root
from exchange_release import ops

cloud=runpy.run_path(str(ops/'nextcloud-library-verify.py'))
nc=cloud['pilot']
base='https://coder.lab.apple1ab.site'
platform='/api/v2/lab/platform'
directory=root/'target/r50-acceptance'
path=directory/'binding.json'


def login(account):
    session=nc['session']()
    url=base+'/api/v2/users/oidc/callback?redirect=%2Flab%2F'
    posted=False
    for _ in range(12):
        require(url.startswith((base+'/',nc['ISS']+'/')),'untrusted redirect')
        response=nc['request'](session,url)
        if not response.is_redirect and not posted:
            match=re.search(r'<form[^>]*action="([^"]+)"',response.text)
            require(match and url.startswith(nc['ISS']+'/'),'IdP login form missing, HTTP '+str(response.status_code)+' on '+('Coder' if url.startswith(base+'/') else 'IdP'))
            action=html.unescape(match[1])
            require(action.startswith(nc['ISS']+'/login-actions/'),'invalid form')
            response=nc['request'](session,action,dict(username=account['username'],password=account['password'],credentialId=''))
            posted=True
        if not response.is_redirect:
            session.close()
            service = 'login provider' if url.startswith(nc['ISS'] + '/') else 'Coder callback'
            raise SystemExit(f'{service} did not complete, HTTP {response.status_code}')
        url=urljoin(url,response.headers['Location'])
        if posted and url.startswith(base+'/lab/'):
            break
    require(posted and url.startswith(base+'/lab/'), 'Coder login did not reach the portal')
    session.headers['Origin']=base
    user=api(session,'/api/v2/users/me')
    me=api(session,platform+'/me')
    require(user['id']==me['subject']['coder_user_id']==account['coder_user_id'] and
            user['username']==account['username'] and me['subject']['is_admin']==(account['username']=='r8-admin'),'Coder identity')
    session.headers['X-Lab-CSRF']=me['csrf_token']
    print('PASS Coder and Policy identity',account['username'])
    return session


def api(session,route,body=None):
    r=session.request('GET' if body is None else 'POST',base+route,json=body,timeout=20,allow_redirects=False)
    require(r.status_code in (200,201),route+' HTTP '+str(r.status_code))
    return r.json()


def binding(apply=False):
    a,ns=pilot()
    student_rollout=a['username'] in ('r22a','r22b')
    me=nc['mapped'](1,a['idp_user_id'])
    cloud['verify'](a,{cloud['student']},False,'absent',True)
    with login(a) as s:
        work=api(s,'/api/v2/workspaces?q=owner:me')
        print('pilot workspace states',[w['latest_build']['status'] for w in work['workspaces']])
        if student_rollout:
            subject=api(s,platform+'/me')['subject']
            require(subject['status']=='active' and not subject['is_admin'],'inactive or privileged')
        else:
            require(all(w['latest_build']['status']=='stopped' for w in work['workspaces']),'pilot active')
    admin=next(acc for acc,roles in cloud['accounts']() if 'admin' in roles)
    require(admin['username']=='r8-admin','operator identity')
    with login(admin) as s:
        route=platform+'/admin/exchange'
        current=api(s,route)
        print('exchange result fields',list(current))
        directory.mkdir(mode=0o700,exist_ok=True)
        require(not directory.is_symlink() and directory.stat().st_mode & 0o077==0,'directory mode')
        prior=json.loads(path.read_text()) if path.exists() else None
        obj=dict(storage_id=prior['storage_id'] if prior else secrets.token_hex(16),
                 coder_uuid=a['coder_user_id'],nc_uid=me,posix_uid=a['posix'],enabled=True,generation=1)
        require(not prior or prior==obj,'pilot identity drift')
        rows=current.get('items')
        require(isinstance(rows,list) and not current.get('next_cursor'),'incomplete bindings')
        matches=[r for r in rows if any(r[key]==obj[key] for key in ('storage_id','coder_uuid','nc_uid','posix_uid'))]
        require(matches in ([],[obj]),'binding conflict')
        if matches:
            print('PASS existing pilot binding')
            return
        if not apply:
            return
        if not prior:
            with path.open('x') as f:
                os.fchmod(f.fileno(),0o600)
                json.dump(obj,f)
                f.flush()
                os.fsync(f.fileno())
        body=dict(issuer=nc['ISS'],subject=a['idp_user_id'],active=True,group_present=True,expected_generation=1,binding=obj)
        require(api(s,route+'/bindings',body)==obj,'binding response')
        require(api(s,route)['items'].count(obj)==1,'binding readback')
        print('PASS one pilot imported, pending')


if __name__=='__main__':
    binding(sys.argv[1:]==['--apply'])

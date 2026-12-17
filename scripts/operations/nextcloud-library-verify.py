"""Read-only OIDC and WebDAV checks, using operator-owned test accounts."""
import argparse
import json
import os
from pathlib import Path
import runpy
import socket
import sys
from xml.etree import ElementTree as ET

here = Path(__file__).resolve().parent
root = here.parents[1]
pilot = runpy.run_path(str(here/'nextcloud-pilot.py'))
check, nc = pilot['check'], pilot['NC']
student, teacher = (pilot['mapped'](1, '/lab-'+role) for role in ('students','teachers'))
sys.path.insert(0, str(root/'deploy/coder-candidate/home-pilot-r22/operator'))


def accounts():
    from common import old_admin
    private = root/'target/r45-teacher/private'
    students = json.loads((root/'target/prepare-home-r22f/private/accounts.json').read_text())['accounts']
    check(sorted(a['username'] for a in students) == ['r22a','r22b'], 'Unexpected students')
    for a in students:
        yield a, {student}
    yield json.loads((private/'teacher.json').read_text()), {teacher}
    yield {**old_admin(), **json.loads((private/'admin-binding.json').read_text())}, {teacher,'admin','lab-library-admins'}


def props(s, uid, folder):
    response = s.request('PROPFIND', nc+'/remote.php/dav/files/'+uid+'/'+folder,
                         headers={'Depth':'0', 'Content-Type':'application/xml',
                                  'X-Requested-With':'XMLHttpRequest'},
                         data=b'<d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:prop><d:resourcetype/><oc:permissions/></d:prop></d:propfind>',
                         timeout=25, allow_redirects=False)
    if response.status_code != 207:
        return response.status_code, None
    doc = ET.fromstring(response.content)
    check(doc.find('.//{DAV:}collection') is not None, 'Expected DAV directory')
    return 207, doc.findtext('.//{http://owncloud.org/ns}permissions')


def verify(account, roles, before, uploads=None, direct=False):
    uid = pilot['mapped'](1, account['idp_user_id'])
    def inspect(s, user):
        check(user['id'] == uid and set(user['groups']) == roles, 'Subject or role mismatch')
        token = s.get(nc+'/csrftoken',timeout=20,allow_redirects=False)
        check(token.status_code == 200, 'CSRF HTTP '+str(token.status_code))
        s.headers['requesttoken'] = token.json()['token']
        status, _ = props(s,uid,'')
        check(status == 207, 'DAV root HTTP '+str(status))
        for folder in ('datasets','models'):
            code, permissions = props(s,uid,folder)
            print(account['username'],folder,'HTTP',code,'permissions',permissions,flush=True)
            if before or roles == {teacher}:
                check(code == 404, 'Unexpected existing directory or mount')
            else:
                check(code == 207 and permissions and 'G' in permissions and
                      not set(permissions).intersection('WCKDNV'), 'Expected read-only DAV folder')
            if direct:
                url=nc+'/apps/lab_library/'+folder
                response=s.get(url,timeout=20,allow_redirects=False)
                allowed=roles != {teacher}
                flag='data-allowed="1"' if allowed else 'data-allowed="0"'
                check(response.status_code==200 and 'id="lab-library-app"' in response.text
                      and flag in response.text and 'data-library="'+folder+'"' in response.text,
                      'Unexpected direct page '+folder+' HTTP '+str(response.status_code))
                print(account['username'],folder,'upload button enabled',allowed)
        if uploads:
            visible = roles != {teacher} and uploads == 'ready'
            for path in ('Library%20Uploads', 'Library%20Uploads/datasets', 'Library%20Uploads/models', 'Library%20Uploads/results'):
                status, perms = props(s,uid,path)
                check((status == 207 and perms and 'C' in perms) if visible else status == 404,
                      'Unexpected upload folder scope for '+account['username']+' HTTP '+str(status))
            print(account['username'], 'upload directories', 'ready' if visible else 'absent')
    result = pilot['login'](account,1,nc+'/apps/user_oidc/code',inspect)
    check(result is not None, 'OIDC login refused')


def main(before, uploads=None, direct=False, r46=False):
    check(os.geteuid() != 0,'Use the project owner for OIDC checks')
    for host in ('cloud.lab.apple1ab.site','idp.lab.apple1ab.site'):
        check(socket.gethostbyname(host)=='192.168.1.206','Unexpected lab gateway')
    identities = list(accounts())
    if uploads:
        test = json.loads(pilot['ACCOUNT'].read_text())
        check(test['username']==pilot['PILOT_NAME'], 'Unexpected acceptance identity')
        identities.append((test,{student}))
    for account,roles in identities:
        if r46 and 'admin' in roles:
            check(account['username']=='r8-admin','unexpected archive administrator')
            roles=roles|{'lab-papers-admins'}
        verify(account,roles,before,uploads,direct)
    print('PASS: checked',len(identities),'OIDC identities and DAV paths')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before',action='store_true')
    parser.add_argument('--uploads',choices=('absent','ready'))
    parser.add_argument('--direct',action='store_true')
    parser.add_argument('--r46',action='store_true',help='require dedicated archive role on r8-admin')
    args = parser.parse_args()
    try:
        main(args.before,args.uploads,args.direct,args.r46)
    except RuntimeError as e:
        raise SystemExit(str(e)) from None
    except Exception as e:
        raise SystemExit('Verification stopped: '+type(e).__name__) from None

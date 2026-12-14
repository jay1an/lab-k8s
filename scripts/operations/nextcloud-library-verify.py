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


def verify(account, roles, before):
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
    result = pilot['login'](account,1,nc+'/apps/user_oidc/code',inspect)
    check(result is not None, 'OIDC login refused')


def main(before):
    check(os.geteuid() != 0,'Use the project owner for OIDC checks')
    socket.getaddrinfo = pilot['resolve']
    for account,roles in accounts():
        verify(account,roles,before)
    print('PASS: checked four OIDC identities and both DAV paths', 'before grants' if before else 'after grants')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before',action='store_true')
    try:
        main(parser.parse_args().before)
    except RuntimeError as e:
        raise SystemExit(str(e)) from None
    except Exception as e:
        raise SystemExit('Verification stopped: '+type(e).__name__) from None

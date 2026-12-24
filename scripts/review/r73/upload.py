"""Verify browser-style uploads in a freshly created QA-only exchange folder."""
import argparse
import json
from pathlib import Path
import secrets
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts/review/r59'))
from portal import accounts, t

web = t.auth.cloud
BASE = web['nc']
MOUNT = '我的实验文件'
EXAMPLE = ROOT / 'web/lab-portal/src/examples/train.py'
STAMP = '1700000000'


def check(session, profile, browser):
    uid = profile['id']
    t.require(uid == web['pilot']['mapped'](1, t.w.a['idp_user_id']), 'wrong identity')
    session.headers['requesttoken'] = session.get(BASE + '/csrftoken', timeout=15).json()['token']
    session.headers['X-Requested-With'] = 'XMLHttpRequest'
    status, perms = web['props'](session, uid, MOUNT)
    t.require(status == 207 and 'C' in (perms or ''), 'exchange not writable')
    folder = MOUNT + '/r73-check-' + secrets.token_hex(14)
    url = BASE + '/remote.php/dav/files/' + uid + '/' + folder
    source = EXAMPLE.read_bytes()
    t.require(len(source) > 0, 'empty sample')

    def dav(method, path='', **kwargs):
        return session.request(method, url + path, allow_redirects=False, timeout=30, **kwargs)

    def confirm(name, data):
        route = '/' + name
        meta = dav('PROPFIND', route, headers={'Depth': '0', 'Content-Type': 'application/xml'},
                   data=b'<d:propfind xmlns:d="DAV:"><d:prop><d:getcontentlength/></d:prop></d:propfind>')
        t.require(meta.status_code == 207, 'metadata HTTP ' + str(meta.status_code))
        size = ET.fromstring(meta.content).findtext('.//{DAV:}getcontentlength')
        read = dav('GET', route)
        t.require(read.status_code == 200 and size == str(len(data)) and read.content == data, 'byte mismatch')
        print('PASS', name, 'PROPFIND and GET', len(data), 'bytes')

    t.require(dav('MKCOL').status_code == 201, 'could not create isolated directory')
    print('Created QA folder', folder.split('/')[-1])
    try:
        name = '/mtime.py'
        headers = {'X-OC-Mtime': STAMP, 'X-OC-Ctime': STAMP, 'If-None-Match': '*', 'Content-Type': 'text/x-python'}
        put = dav('PUT', name, data=source, headers=headers)
        print('New upload HTTP', put.status_code, 'mtime', put.headers.get('X-OC-MTime'))
        t.require(put.status_code == 201, 'initial upload')
        confirm(name[1:], source)
        retry = dav('PUT', name, data=b'changed', headers=headers)
        t.require(retry.status_code == 412, 'create-only retry must not replace data')
        confirm(name[1:], source)
        headers.pop('If-None-Match')
        headers['If-Match'] = dav('GET', name).headers['ETag']
        replacement = source + b'\n# second version\n'
        t.require(dav('PUT', name, data=replacement, headers=headers).status_code == 204, 'update failed')
        confirm(name[1:], replacement)
        if browser:
            cookies = [dict(name=c.name, value=c.value, url=BASE, secure=True, httpOnly=c.has_nonstandard_attr('HttpOnly'))
                       for c in session.cookies if c.domain.lstrip('.') == 'cloud.lab.apple1ab.site']
            args = dict(cookies=cookies, base=BASE, folder=folder, uid=uid)
            subprocess.run(['node', Path(__file__).with_suffix('.cjs')], input=json.dumps(args), text=True,
                           cwd=ROOT, check=True, timeout=90)
            confirm('train.py', source)
        t.require(web['props'](session, uid, MOUNT)[0] == 207, 'mount unavailable after upload')
    finally:
        t.require(dav('DELETE').status_code == 204, 'QA folder cleanup failed')
        t.require(dav('PROPFIND', headers={'Depth': '0'}).status_code == 404, 'QA folder still exists')
        print('PASS QA folder removed')
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--browser', action='store_true')
    args = parser.parse_args()
    t.require(BASE == 'https://cloud.lab.apple1ab.site' and t.w.a['username'] == accounts['qa'], 'QA only')
    result = web['pilot']['login'](t.w.a, 1, BASE + '/apps/user_oidc/code',
                                   lambda s, u: check(s, u, args.browser))
    t.require(result is not None, 'QA login')


if __name__ == '__main__':
    main()

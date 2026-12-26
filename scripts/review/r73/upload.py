"""Verify browser-style uploads in a freshly created QA-only exchange folder."""

import argparse
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts/operations'))
import exchange_pilot as auth
from verification_accounts import select

web = auth.cloud
BASE = web['nc']
MOUNT = '我的实验文件'
EXAMPLE = ROOT / 'services/lab-runtime/internal/training/examples/train.py'
STAMP = '1700000000'


def sample_times(dav, source):
    """Serial, bounded test through the same public URL, in the new QA folder only."""
    headers = {'X-OC-Mtime': STAMP, 'X-OC-Ctime': STAMP, 'If-None-Match': '*'}
    for index, size in enumerate((0, 0, 0, 1, 8, 32)):
        data = secrets.token_bytes(size * 1024 * 1024) if size else source
        path = '/sample-%d.%s' % (index, 'bin' if size else 'py')
        before = time.monotonic()
        put = dav('PUT', path, data=data, headers=headers)
        stored = time.monotonic()
        auth.require(put.status_code == 201, 'timed PUT HTTP ' + str(put.status_code))
        read = dav('GET', path)
        end = time.monotonic()
        auth.require(read.status_code == 200 and read.content == data, 'timed GET mismatch')
        print(
            'QA DAV',
            len(data),
            'bytes, PUT ms',
            round((stored - before) * 1000),
            'GET ms',
            round((end - stored) * 1000),
            'identical',
        )


def clear_qa_trash(session, uid, folder, created):
    """Remove only this run's uniquely named test directory from QA trash."""
    name = folder.split('/')[-1]
    auth.require(
        uid == web['pilot']['mapped'](1, account['idp_user_id'])
        and re.fullmatch(r'r73-check-[0-9a-f]{28}', name)
        and folder == MOUNT + '/' + name,
        'unexpected test directory',
    )
    base = '/remote.php/dav/trashbin/' + uid + '/trash'
    body = (
        b'<d:propfind xmlns:d="DAV:" xmlns:n="http://nextcloud.org/ns"><d:prop>'
        b'<n:trashbin-original-location/><n:trashbin-deletion-time/></d:prop></d:propfind>'
    )
    records = session.request(
        'PROPFIND',
        BASE + base,
        headers={'Depth': '1', 'Content-Type': 'application/xml'},
        data=body,
        timeout=20,
        allow_redirects=False,
    )
    if records.status_code == 404:
        return
    auth.require(records.status_code == 207, 'unexpected QA trash response')
    targets = []
    for row in ET.fromstring(records.content).findall('{DAV:}response'):
        original = row.findtext('.//{http://nextcloud.org/ns}trashbin-original-location') or ''
        if original.strip('/') != folder:
            continue
        stamp = row.findtext('.//{http://nextcloud.org/ns}trashbin-deletion-time') or ''
        path = base + '/' + name + '.d' + stamp
        auth.require(
            stamp.isdecimal()
            and created - 5 <= int(stamp) <= time.time() + 5
            and (row.findtext('{DAV:}href') or '').rstrip('/') == path,
            'QA trash identity changed',
        )
        targets.append(path)
    auth.require(len(targets) <= 1, 'ambiguous QA trash result')
    if targets:
        deleted = session.delete(BASE + targets[0], allow_redirects=False, timeout=20)
        auth.require(deleted.status_code == 204, 'QA trash cleanup failed')
        print('PASS this run’s QA fixture removed from trash')


def check(session, profile, account, browser, timings):
    uid = profile['id']
    auth.require(uid == web['pilot']['mapped'](1, account['idp_user_id']), 'wrong identity')
    session.headers['requesttoken'] = session.get(BASE + '/csrftoken', timeout=15).json()['token']
    session.headers['X-Requested-With'] = 'XMLHttpRequest'
    status, perms = web['props'](session, uid, MOUNT)
    auth.require(status == 207 and 'C' in (perms or ''), 'exchange not writable')
    folder = MOUNT + '/r73-check-' + secrets.token_hex(14)
    url = BASE + '/remote.php/dav/files/' + uid + '/' + folder
    source = EXAMPLE.read_bytes()
    auth.require(len(source) > 0, 'empty sample')

    def dav(method, path='', **kwargs):
        return session.request(method, url + path, allow_redirects=False, timeout=30, **kwargs)

    def confirm(name, data):
        route = '/' + name
        meta = dav(
            'PROPFIND',
            route,
            headers={'Depth': '0', 'Content-Type': 'application/xml'},
            data=b'<d:propfind xmlns:d="DAV:"><d:prop><d:getcontentlength/></d:prop></d:propfind>',
        )
        auth.require(meta.status_code == 207, 'metadata HTTP ' + str(meta.status_code))
        size = ET.fromstring(meta.content).findtext('.//{DAV:}getcontentlength')
        read = dav('GET', route)
        auth.require(
            read.status_code == 200 and size == str(len(data)) and read.content == data, 'byte mismatch'
        )
        print('PASS', name, 'PROPFIND and GET', len(data), 'bytes')

    created = time.time()
    auth.require(dav('MKCOL').status_code == 201, 'could not create isolated directory')
    print('Created QA folder', folder.split('/')[-1])
    try:
        name = '/mtime.py'
        headers = {
            'X-OC-Mtime': STAMP,
            'X-OC-Ctime': STAMP,
            'If-None-Match': '*',
            'Content-Type': 'text/x-python',
        }
        put = dav('PUT', name, data=source, headers=headers)
        print('New upload HTTP', put.status_code, 'mtime', put.headers.get('X-OC-MTime'))
        auth.require(put.status_code == 201, 'initial upload')
        confirm(name[1:], source)
        retry = dav('PUT', name, data=b'changed', headers=headers)
        auth.require(retry.status_code == 412, 'create-only retry must not replace data')
        confirm(name[1:], source)
        headers.pop('If-None-Match')
        headers['If-Match'] = dav('GET', name).headers['ETag']
        replacement = source + b'\n# second version\n'
        auth.require(
            dav('PUT', name, data=replacement, headers=headers).status_code == 204, 'update failed'
        )
        confirm(name[1:], replacement)
        if browser:
            cookies = [
                dict(
                    name=c.name,
                    value=c.value,
                    url=BASE,
                    secure=True,
                    httpOnly=c.has_nonstandard_attr('HttpOnly'),
                )
                for c in session.cookies
                if c.domain.lstrip('.') == 'cloud.lab.apple1ab.site'
            ]
            args = dict(cookies=cookies, base=BASE, folder=folder, uid=uid)
            subprocess.run(
                ['node', Path(__file__).with_suffix('.cjs')],
                input=json.dumps(args),
                text=True,
                cwd=ROOT,
                check=True,
                timeout=90,
            )
            confirm('train.py', source)
        # Keep the browser fixture independent of the table's sort and virtual scroll.
        if timings:
            sample_times(dav, source)
        auth.require(web['props'](session, uid, MOUNT)[0] == 207, 'mount unavailable after upload')
    finally:
        auth.require(dav('DELETE').status_code == 204, 'QA folder cleanup failed')
        auth.require(dav('PROPFIND', headers={'Depth': '0'}).status_code == 404, 'QA folder still exists')
        print('PASS QA folder removed')
        clear_qa_trash(session, uid, folder, created)
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--browser', action='store_true')
    parser.add_argument(
        '--timings', action='store_true', help='also transfer up to 42 MiB in each direction'
    )
    args = parser.parse_args()
    account = select('qa', auth)
    result = web['pilot']['login'](
        account,
        1,
        BASE + '/apps/user_oidc/code',
        lambda s, u: check(s, u, account, args.browser, args.timings),
    )
    auth.require(result is not None, 'QA login')


if __name__ == '__main__':
    main()

"""Only the R44 QA user, unique test paths, no writes to other accounts."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from urllib.parse import quote, unquote
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts/review'))
from r76 import workspace

web = workspace.web
t = web.workspace.trial.t
require = web.require
cloud = t.auth.cloud
BASE = 'https://cloud.lab.apple1ab.site'
EXAMPLE = ROOT / 'services/lab-runtime/internal/training/examples/train.py'
RECEIPT = ROOT / 'target/r76/personal-test.json'
PROJECTS = '我的项目'
RESULTS = '训练结果'


def save(data):
    tmp = RECEIPT.with_suffix('.tmp')
    with tmp.open('x', encoding='utf-8') as out:
        json.dump(data, out)
    tmp.replace(RECEIPT)


def receipt(start=False):
    require(not RECEIPT.is_symlink(), 'unexpected QA state')
    if start and not RECEIPT.exists():
        save({'name': 'r76-check-' + secrets.token_hex(14), 'run': str(uuid.uuid4())})
    data = json.loads(RECEIPT.read_text())
    require(re.fullmatch(r'r76-check-[a-f0-9]{28}', data['name']) and
            str(uuid.UUID(data['run'])) == data['run'], 'invalid QA path')
    for field in ('task', 'cancelled'):
        if field in data:
            require(str(uuid.UUID(data[field])) == data[field], 'invalid QA task')
    if 'weight' in data:
        require(re.fullmatch(r'linear-[-a-zA-Z0-9_]+\.pt', data['weight']), 'invalid QA weight')
    return data


class Files:
    def __init__(self, session, profile):
        self.uid = profile['id']
        require(self.uid == cloud['pilot']['mapped'](1, t.w.a['idp_user_id']), 'not QA')
        self.session = session
        self.session.headers['requesttoken'] = session.get(BASE + '/csrftoken', timeout=15).json()['token']
        self.session.headers['X-Requested-With'] = 'XMLHttpRequest'
        self.base = BASE + '/remote.php/dav/files/' + self.uid + '/'

    def call(self, method, path, expected, **kw):
        response = self.session.request(method, self.base + quote(path, safe='/'),
                                        allow_redirects=False, timeout=45, **kw)
        print(method, 'HTTP', response.status_code)
        require(response.status_code in expected, 'unexpected response for ' + method)
        return response

    def exists(self, path):
        return self.call('PROPFIND', path, [207, 404], headers={'Depth': '0'}).status_code == 207

    def names(self, path):
        doc = self.call('PROPFIND', path, [207], headers={'Depth': '1'})
        return {unquote(i.text).rstrip('/').split('/')[-1] for i in
                ET.fromstring(doc.content).findall('{DAV:}response/{DAV:}href')} - {path.rsplit('/', 1)[-1]}

    def confirm(self, path, data):
        response = self.call('GET', path, [200])
        require(response.content == data, 'different file content')
        return response.headers['ETag']

    def browser(self, script, **options):
        cookies = [dict(name=c.name, value=c.value, url=BASE, secure=True,
                        httpOnly=c.has_nonstandard_attr('HttpOnly')) for c in self.session.cookies
                   if c.domain.lstrip('.') == 'cloud.lab.apple1ab.site']
        require(cookies, 'Cloud login missing')
        args = dict(cookies=cookies, base=BASE, uid=self.uid, **options)
        subprocess.run(['node', ROOT / 'scripts/review' / script], input=json.dumps(args), text=True,
                       cwd=ROOT, check=True, timeout=100)


def visit(action):
    require(t.w.a['username'] == 'r44qaabf396' and t.owner == web.QA and cloud['nc'] == BASE, 'QA only')

    def run(session, profile):
        action(Files(session, profile))
        return True
    require(cloud['pilot']['login'](t.w.a, 1, BASE + '/apps/user_oidc/code', run) is not None, 'Cloud login')


def upload(files, data):
    folder = PROJECTS + '/' + data['name']
    sample = EXAMPLE.read_bytes()
    require(sample and not data.get('clean'), 'empty sample or closed test')
    if not data.get('created'):
        require(not files.exists(folder), 'QA folder collision')
        files.call('MKCOL', folder, [201])
        data['created'] = True
        save(data)
    path = folder + '/mtime.py'
    headers = {'X-OC-Mtime': '1700000000', 'If-None-Match': '*', 'Content-Type': 'text/x-python'}
    updated = sample + b'\n# updated in Cloud\n'
    if not files.exists(path):
        files.call('PUT', path, [201], data=sample, headers=headers)
    existing = files.call('GET', path, [200])
    require(existing.content in (sample, updated), 'initial project mismatch')
    if existing.content == sample:
        files.call('PUT', path, [412], data=b'duplicate', headers=headers)
        token = files.confirm(path, sample)
        files.call('PUT', path, [204], data=updated, headers={'If-Match': token})
    files.confirm(path, updated)
    if not files.exists(folder + '/train.py'):
        files.browser('r73/upload.cjs', folder=folder)
    files.confirm(folder + '/train.py', sample)
    data['uploaded'] = True
    save(data)
    print('PASS real Files upload, duplicate rejection, update and exact bytes')


def results(files, data):
    require(data.get('task') and not data.get('clean'), 'train first')
    folder = RESULTS + '/' + data['task']
    require(data['task'] in files.names(RESULTS), 'the task was missing from the Files listing')
    require(files.names(folder) == {'train.py', 'mtime.py', 'outputs'}, 'unexpected project copy')
    require(files.names(folder + '/outputs') == {data['weight']}, 'unexpected weights')
    files.confirm(folder + '/train.py', EXAMPLE.read_bytes())
    path = folder + '/outputs/' + data['weight']
    result = files.call('GET', path, [200])
    body = result.content
    require(1024 < len(body) < 65536 and body[:4] == b'PK\x03\x04', 'unexpected weights format')
    digest = hashlib.sha256(body).hexdigest()
    require(data.get('sha', digest) == digest, 'changed weights')
    data.update(sha=digest, size=len(body))
    save(data)
    require(not files.exists(folder + '/console.log'), 'runner artifacts visible')
    files.call('PUT', folder + '/readonly-check.txt', [403, 405],
               data=b'results are read only', headers={'If-None-Match': '*'})
    require(not files.exists(folder + '/readonly-check.txt'), 'written to read-only results')
    files.confirm(path, body)
    print('PASS output discoverable in Files, source, read-only results and', len(body), 'bytes downloaded')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('upload', 'results'))
    parser.add_argument('--new', action='store_true', help='start a fresh upload after verified cleanup')
    args = parser.parse_args()
    require(web.svc.k('config', 'current-context') == web.CONTEXT, 'cluster')
    if args.new:
        require(args.action == 'upload', '--new needs upload')
        previous = receipt()
        require(previous.get('checked') and previous.get('clean'), 'only rotate a completed test')
        record = RECEIPT.with_name(previous['name'] + '-completed.json')
        require(not os.path.lexists(record), 'receipt collision')
        RECEIPT.rename(record)
    data = receipt(args.action == 'upload')
    if args.action == 'upload':
        visit(lambda files: upload(files, data))
    elif args.action == 'results':
        visit(lambda files: results(files, data))


if __name__ == '__main__':
    os.umask(0o077)
    RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    with RECEIPT.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        main()

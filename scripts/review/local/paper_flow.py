"""Exercise current PHP routes and the real queue receiver on synthetic documents."""
from contextlib import ExitStack
from hashlib import sha256
import json
import re
import subprocess
import sys

import requests

from .cloud_instance import CLOUD

FILES = {
    '01-论文材料/论文 #1.pdf': b'%PDF-1.4\n% local fixture only\n%%EOF\n',
    '02-原始数据/实验.csv': '序号,类别,数量\n1,样本,2\n'.encode(),
    '04-实验代码/train.py': b'print("local fixture")\n',
}


def check(condition, detail):
    if not condition:
        raise AssertionError(detail)


def token(response):
    match = re.search(r'data-request-?token="([^"]+)"', response.text)
    check(response.status_code == 200 and match, f'local Cloud form unavailable ({response.status_code})')
    return match[1]


class Papers:
    def __init__(self, app, user, sessions):
        self.web = sessions.enter_context(requests.Session())
        self.web.trust_env = False
        self.web.headers['Origin'] = app.base
        self.user = user
        page = app.base + '/index.php/apps/lab_papers/'
        self.api = page + 'api/v2'
        login = app.base + '/login'
        csrf = token(self.web.get(login, timeout=15, allow_redirects=False))
        response = self.web.post(login, data={'user': user, 'password': app.passwords[user],
                                 'requesttoken': csrf}, headers={'requesttoken': csrf},
                                 timeout=60, allow_redirects=False)
        check(response.status_code in (302, 303), f'login failed for local {user} ({response.status_code})')
        self.web.headers['requesttoken'] = token(self.web.get(page, timeout=15, allow_redirects=False))

    def call(self, path, data=None, *, params=None, status=200, download=False):
        method = 'GET' if data is None else 'POST'
        headers = {'Content-Type': 'application/octet-stream'} if isinstance(data, bytes) else {}
        response = self.web.request(method, self.api + path, params=params, data=data, headers=headers,
                                    timeout=20, allow_redirects=False)
        if response.status_code != status:
            code = ''
            if 'application/json' in response.headers.get('Content-Type', ''):
                code = response.json().get('error', {}).get('code', '')
            raise AssertionError(f'{self.user} {method} {path} expected {status}, got {response.status_code} {code}')
        if status < 400:
            return response.content if download else response.json()['data']

    def upload(self, url, path, content):
        init = {'path': path, 'size': len(content), 'sha256': sha256(content).hexdigest()}
        start = self.call(url + '/files/init', init)
        check(start['offset'] == 0, 'unexpected first offset')
        key = {'uploadId': start['uploadId']}
        split = len(content) // 2
        for offset, piece in ((0, content[:split]), (split, content[split:])):
            result = self.call(url + '/files/chunk', piece, params={**key, 'offset': offset})
            check(result['offset'] == offset + len(piece), 'wrong chunk offset')
            if offset == 0:
                resume = self.call(url + '/files/init', init)
                check(resume['uploadId'] == key['uploadId'] and resume['offset'] == split, 'resume failed')
        self.call(url + '/files/complete', key)

    def act(self, paper, action, state, **fields):
        url = f"/papers/{paper['id']}/{action}"
        updated = self.call(url, {'revision': paper['revision'], **fields})
        check(updated['state'] == state, f"after {action} expected {state}, got {updated['state']}")
        return updated

    def compare(self, paper):
        entries = {f['path']: f for f in paper['files'] if not f['isDir']}
        check(entries.keys() == FILES.keys(), 'unexpected file list')
        for path, content in FILES.items():
            actual = self.call(f"/papers/{paper['id']}/download",
                               params={'fileId': entries[path]['fileId']}, download=True)
            check(actual == content, f'download mismatch for {path}')


def receive(app, paper):
    def cli(*args):
        command = [sys.executable, '-IB', CLOUD / 'paper_archive/cli.py',
                   '--archive-root', app.archive, *args]
        run = subprocess.run(command, cwd=app.root, env=app.env, timeout=20, capture_output=True, check=True)
        return json.loads(run.stdout)

    pid, version = paper['id'], paper['version']
    folder = app.queue / pid / f'v{version}'
    manifest = (folder / 'manifest.json').read_bytes()
    digest = sha256(manifest).hexdigest()
    check((folder / 'READY').read_text().strip() == digest, 'queue marker mismatch')
    check(json.loads(manifest)['number'] == paper['number'], 'queue number mismatch')

    receipt = app.archive / 'receipts' / pid / f'v{version}.json'
    cli('--cycle', '--queue-root', app.queue)
    before = receipt.read_bytes()
    check(json.loads(before)['manifestSha256'] == digest, 'invalid receipt')
    cli('--cycle', '--queue-root', app.queue)
    check(receipt.read_bytes() == before, 'repeat cycle changed receipt')
    check(cli('--verify')['ok'], 'archive verification failed')

    selection, output = app.root / 'version.json', app.root / 'export'
    selection.write_text(json.dumps([{'paperId': pid, 'version': version}]))
    exported = cli('--export-list', selection, '--export-out', output)
    check(exported['versions'] == 1 and exported['files'] == len(FILES), 'unexpected export count')
    batch = output / pid / f'v{version}'
    check((batch / 'manifest.json').read_bytes() == manifest, 'manifest changed')
    for path, content in FILES.items():
        check((batch / path).read_bytes() == content, f'export mismatch for {path}')


def verify(app):
    with ExitStack() as sessions:
        admin, student, advisor, peer = (Papers(app, user, sessions) for user in ('admin', 'student', 'advisor', 'peer'))
        admin.call('/assign', {'studentUid': 'student', 'advisorUids[]': ['advisor'], 'reason': '本地验收'})
        paper = student.call('/papers', {'title': '训练数据对模型结果的影响', 'authors[]': 'Student One',
                                         'advisor': 'advisor'}, status=201)
        url = '/papers/' + paper['id']
        check(paper['state'] == 'draft', 'draft missing')
        for role in (peer, advisor):
            role.call(url, status=403)
        for path, content in FILES.items():
            student.upload(url, path, content)
        draft = student.call(url)
        student.compare(draft)
        print('PASS personal draft, three resumable uploads and byte-identical downloads')

        review = student.act(draft, 'submit', 'review')
        peer.call(url, status=403)
        advisor.compare(advisor.call(url))
        withdrawn = student.act(review, 'withdraw', 'draft')
        student.compare(withdrawn)
        advisor.call(url + '/approve', {'revision': review['revision']}, status=409)
        revised = student.act(withdrawn, 'save', 'draft', notes='已核对实验原始数据')
        review = student.act(revised, 'submit', 'review')
        returned = advisor.act(review, 'return', 'returned', reason='请补充实验条件')
        revised = student.act(returned, 'save', 'returned', notes='实验条件已补充')
        review = student.act(revised, 'submit', 'review')
        print('PASS withdraw, saved revision, advisor return and resubmission')

        queued = advisor.act(review, 'approve', 'queued')
        check(queued['number'], 'archive number missing')
        for action in ('withdraw', 'save'):
            student.call(url + '/' + action, {'revision': queued['revision']}, status=409)
        receive(app, queued)
        archived = student.call(url)
        check(archived['state'] == 'archived' and archived['archivedAt'], 'receipt not shown')
        check(archived['number'] == queued['number'], 'changed archive number')
        student.compare(archived)
        student.call(url + '/save', {'revision': archived['revision'], 'notes': 'after'}, status=409)
        peer.call(url, status=403)
        print('PASS advisor approval, receipt, replay, read-only archive and exact export of three files')

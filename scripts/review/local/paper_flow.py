"""Exercise current PHP routes and the real queue receiver on synthetic documents."""
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
import re
import subprocess
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

import requests

from .cloud_instance import CLOUD
from .paper_bundles import verify_bundles
from .paper_checks import check
from .paper_metadata import verify_metadata
from .paper_revisions import recover_revision
from .paper_uploads import verify_uploads

FILES = {
    '01-论文材料/论文 #1.pdf': b'%PDF-1.4\n% local fixture only\n%%EOF\n',
    '02-原始数据/实验.csv': '序号,类别,数量\n1,样本,2\n'.encode(),
    '04-实验代码/train.py': b'print("local fixture")\n',
}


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

    def compare(self, paper, expected=FILES):
        entries = {f['path']: f for f in paper['files'] if not f['isDir']}
        check(entries.keys() == expected.keys(), 'unexpected file list')
        for path, content in expected.items():
            actual = self.call(f"/papers/{paper['id']}/download",
                               params={'fileId': entries[path]['fileId']}, download=True)
            check(actual == content, f'download mismatch for {path}')


def check_names(student, files):
    for path in ('manifest.json', 'data/manifest.json', 'snapshot.json', 'paper.json', 'a/_归档清单.txt',
                 'd/./x', 'd//x', 'd/../file', 'd\\x', 'd/tab\tfile', '/root', 'a/' + '文' * 86):
        student.call(files + '/init', {'path': path, 'size': 6}, status=400)

    for original, alias in [('图表/Cafe\u0301.csv', '图表/Café.csv'), ('dataset/ß.txt', 'DataSet/SS.txt'),
                            ('raw/run..csv', 'raw/RUN..csv'), ('code/V1/a.py', 'code/v1/b.py')]:
        upload = student.call(files + '/init', {'path': original, 'size': 6})
        if original.startswith('图表'):
            resume = student.call(files + '/init', {'path': alias, 'size': 6})
            check(resume == upload, 'NFC resume allocated a new upload')
        else:
            student.call(files + '/init', {'path': alias, 'size': 6}, status=409)
        student.call(files + '/mkdir', {'path': alias}, status=409)
        student.call(files + '/cancel', {'uploadId': upload['uploadId']})
    print('PASS reserved paths, implicit parents, NFC resume and case-equivalent uploads')


def edit_files(student, url, app):
    files = url + '/files'
    check_names(student, files)
    student.call(files + '/mkdir', {'path': '实验记录'})
    folders = student.call(files)['items']
    folder = next(f['fileId'] for f in folders if f['path'] == '实验记录' and f['isDir'])
    start = student.call(files + '/init', {'path': '实验记录/a.b', 'size': 5})
    student.call(files + '/rename', {'fileId': folder, 'path': '记录'}, status=409)
    student.call(files + '/delete', {'fileId': folder}, status=409)
    student.call(files + '/cancel', {'uploadId': start['uploadId']})
    nested = '实验记录/第一轮/说明.txt'
    sample = '一次训练'.encode()
    student.upload(url, nested, sample)
    child = next(f for f in student.call(files)['items'] if f['path'] == nested)
    student.call(files + '/delete', {'fileId': folder}, status=409)
    student.call(files + '/rename', {'fileId': folder, 'path': '实验记录/归档'}, status=400)
    student.call(files + '/rename', {'fileId': folder, 'path': '01-论文材料'}, status=409)
    student.call(files + '/init', {'path': nested, 'size': len(sample)}, status=409)
    student.call(files + '/rename', {'fileId': folder, 'path': '原始记录'})
    updated = student.call(files)['items']
    check(any(f['fileId'] == folder and f['path'] == '原始记录' for f in updated), 'folder rename missing')
    key = {'fileId': child['fileId']}
    check(any(f['fileId'] == child['fileId'] and f['path'] == '原始记录/第一轮/说明.txt' for f in updated),
          'nested file did not move with its folder')
    check(student.call(url + '/download', params=key, download=True) == sample, 'folder rename changed content')
    student.call(files + '/delete', key)
    student.call(files + '/delete', {'fileId': folder})

    content = b'run,accuracy\n1,0.95\n'
    upload = student.call(files + '/init', {'path': 'partial.csv', 'size': len(content),
                                            'sha256': sha256(content).hexdigest()})
    key = {'uploadId': upload['uploadId']}
    student.call(files + '/chunk', content[:5], params={**key, 'offset': 0})
    result = student.call(files + '/cancel', key)
    check(result['cancelled'] == key['uploadId'], 'partial file not cancelled')
    student.call(files + '/complete', key, status=404)

    # Import the student's own file from a real (temporary, loopback-only) Files home.
    dav = app.base + '/remote.php/dav/files/student/experiment.csv'
    response = student.web.put(dav, data=content, timeout=20, allow_redirects=False)
    check(response.status_code == 201, f'missing DAV fixture ({response.status_code})')
    props = student.web.request('PROPFIND', dav, timeout=20, allow_redirects=False,
                                data=b'<propfind xmlns="DAV:" xmlns:oc="http://owncloud.org/ns">'
                                     b'<prop><oc:fileid/></prop></propfind>',
                                headers={'Depth': '0', 'Content-Type': 'application/xml'})
    check(props.status_code == 207, f'missing DAV metadata ({props.status_code})')
    node = int(ElementTree.fromstring(props.content).findtext('.//{http://owncloud.org/ns}fileid'))
    student.call(files + '/import', {'nodeId': node, 'path': 'data/manifest.json'}, status=400)
    imported = student.call(files + '/import', {'nodeId': node, 'path': 'experiment.csv'})
    student.call(files + '/init', {'path': 'Experiment.CSV', 'size': 5}, status=409)
    student.call(files + '/rename', {'fileId': imported['fileId'], 'path': '_归档占用.txt'}, status=400)
    file_id = {'fileId': imported['fileId']}
    check(student.call(url + '/download', params=file_id, download=True) == content, 'import changed bytes')
    student.call(files + '/delete', file_id)
    check(not any(f['path'] in ('experiment.csv', 'partial.csv', '原始记录') for f in student.call(files)['items']),
          'draft cleanup incomplete')
    print('PASS nested move, duplicate and nonempty folder checks, cancel, Files import, download and removal')


def unfinished_upload(url, paper, student, admin, action):
    # The first browser can disappear after registering without receiving an ID.
    init = {'path': '意外中断/原始记录.csv', 'size': 5, 'sha256': sha256(b'12345').hexdigest(),
            'version': paper['version']}
    student.call(url + '/files/init', {**init, 'version': paper['version'] + 1}, status=409)
    key = {'uploadId': student.call(url + '/files/init', init)['uploadId']}
    student.call(url + '/files/chunk', b'12', params={**key, 'offset': 0})
    student.call(url + '/files/init', {**init, 'sha256': sha256(b'12340').hexdigest()}, status=409)
    draft = student.call(url)
    check(draft['pendingUploads'] == [{**key, **{k: init[k] for k in ('path', 'size', 'sha256')}, 'offset': 2}],
          'owner cannot resume lost upload')
    check('pendingUploads' not in admin.call(url), 'upload ID leaked to a reviewer')
    check(student.call(url + '/files/init', init)['offset'] == 2, 'wrong resume offset')
    student.call(url + '/' + action, {'revision': paper['revision']}, status=409)
    if paper['state'] == 'returned':
        student.call(url + '/withdraw', {'revision': paper['revision'], 'version': paper['version'],
                                         'intent': 'finish'}, status=409)
        check(student.call(url)['state'] == 'returned', 'ended a review with unfinished files')
    student.call(url + '/files/cancel', key)
    check(student.call(url)['pendingUploads'] == [], 'cancelled upload persisted')
    print('PASS owner-only recovery, expected version, conflicting file and', action, 'guard')


def verify_exports(app, paper, admin, student, peer):
    selection = {'paperId': paper['id'], 'version': paper['version']}
    peer.call('/export', params=selection, status=403)

    def check_zip(version):
        data = student.call('/export', params={**selection, 'version': version}, download=True)
        with ZipFile(BytesIO(data)) as bundle:
            check(set(bundle.namelist()) == {'paper.json', *FILES}, 'unexpected ZIP entries')
            metadata = json.loads(bundle.read('paper.json'))
            check(metadata['version'] == version, 'wrong ZIP version')
            check(not {'lastDecision', 'reviewBaseline'}.intersection(metadata),
                  'internal receipt or comparison data exposed in ZIP')
            if version == paper['version']:
                check(metadata['number'] == paper['number'], 'wrong ZIP number')
            for path, content in FILES.items():
                check(bundle.read(path) == content, f'ZIP byte mismatch for {path}')

    for version in (paper['version'], paper['version'] - 1):
        # Same length, changed bytes. The actual ZIP must be checked, including snapshots.
        name = next(iter(FILES))
        item = next(f for f in paper['files'] if f['path'] == name)
        root = app.root / 'papers'
        path = (root / 'files' / paper['id'] / item['fileId'] if version == paper['version']
                else root / 'versions' / paper['id'] / f'v{version}' / name)
        original = path.read_bytes()
        path.write_bytes(b'x' * len(original))
        try:
            student.call('/export', params={**selection, 'version': version}, status=503)
        finally:
            path.write_bytes(original)
        check_zip(version)

    def sheet(data, expected):
        with ZipFile(BytesIO(data)) as workbook:
            tree = ElementTree.fromstring(workbook.read('xl/worksheets/sheet1.xml'))
            cells = set(tree.itertext())
            check(cells >= set(expected), 'missing worksheet values')

    student.call('/export', params={'type': 'ledger'}, status=403)
    student.call('/exports', {'type': 'files'}, status=403)
    sheet(admin.call('/export', params={'type': 'ledger', 'year': '2024'}, download=True),
          [paper['title'], 'archived', '2024'])
    sheet(admin.call('/export', params={'type': 'audit'}, download=True), ['withdraw', 'approve'])
    job = admin.call('/exports', {'type': 'files'}, status=202)
    url = '/exports/' + job['id']
    check(admin.call(url)['status'] == 'done', 'export incomplete')
    student.call(url, status=403)
    student.call(url + '/download', status=403)
    result = admin.call(url + '/download', download=True)
    sheet(result, FILES)
    check(admin.call(url + '/download', download=True) == result, 'admin download lost on repeat')
    leftovers = [path for prefix in ('labzip', 'labxlsx') for path in app.root.glob(prefix + '*')]
    check(not leftovers, f'one-off downloads left {len(leftovers)} temporary files')
    print('PASS current + historical ZIP, ledger, review history, repeatable admin index and temp cleanup')


def simulate_unavailable_material(app, student, paper):
    """Temporarily move one fixture file out of a local returned draft."""
    root = app.root / 'papers'
    pid = paper['id']
    url = '/papers/' + pid
    metadata = root / 'papers' / (pid + '.json')
    before = metadata.read_bytes()
    entry = next(f for f in paper['files'] if f['path'].endswith('train.py'))
    source = root / 'files' / pid / entry['fileId']
    parked = source.rename(app.root / 'temporary-missing-code')
    try:
        student.call('/export', params={'paperId': pid}, status=503)
        student.call(url + '/revise', {'revision': paper['revision']}, status=503)
        check(metadata.read_bytes() == before, 'failed snapshot advanced the paper')
        check(not list((root / 'versions' / pid).glob('v*')), 'incomplete version left on disk')
    finally:
        parked.rename(source)
    student.compare(student.call(url))
    print('PASS unavailable material blocks partial exports and revisions without changing the original')


def receive(app, paper, *, receiver, expected=FILES):
    def cli(*args):
        command = [sys.executable, '-IB', receiver,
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

    selection, output = app.root / 'version.json', app.root / f'export-{pid}-{version}'
    selection.write_text(json.dumps([{'paperId': pid, 'version': version}]))
    exported = cli('--export-list', selection, '--export-out', output)
    check(exported['versions'] == 1 and exported['files'] == len(expected), 'unexpected export count')
    batch = output / pid / f'v{version}'
    check((batch / 'manifest.json').read_bytes() == manifest, 'manifest changed')
    for path, content in expected.items():
        check((batch / path).read_bytes() == content, f'export mismatch for {path}')


def verify(app, *, receiver=CLOUD / 'paper_archive/cli.py', drill=False):
    with ExitStack() as sessions:
        names = ('admin', 'student', 'advisor', 'coadvisor', 'peer')
        admin, student, advisor, coadvisor, peer = (Papers(app, user, sessions) for user in names)
        admin.call('/assign', {'studentUid': 'student', 'advisorUids[]': ['advisor', 'coadvisor'], 'reason': '本地验收'})
        student.call('/directory', status=403)
        student.call('/papers')  # An empty installation has no draft directory yet.
        check(any(p['uid'] == 'student' for p in admin.call('/directory')['items']), 'directory missing student')
        check({a['uid'] for a in student.call('/me')['advisors']} == {'advisor', 'coadvisor'}, 'bad advisors')
        paper = student.call('/papers', {'title': '训练数据对模型结果的影响', 'authors[]': 'Student One',
                                         'advisor': 'advisor'}, status=201)
        url = '/papers/' + paper['id']
        check(paper['state'] == 'draft', 'draft missing')
        for role in (peer, advisor):
            role.call(url, status=403)
        verify_metadata(app, student, admin, paper)
        edit_files(student, url, app)
        verify_uploads(student, app, url)
        for path, content in FILES.items():
            student.upload(url, path, content)
        draft = student.call(url)
        student.compare(draft)
        # PDF preview and the original download share this authenticated stream.
        file_id = next(f['fileId'] for f in draft['files'] if not f['isDir'])
        for role in (peer, advisor):
            role.call(url + '/download', params={'fileId': file_id}, status=403)
        print('PASS personal draft, three resumable uploads and byte-identical downloads')

        unfinished_upload(url, draft, student, admin, 'submit')
        review = student.act(draft, 'submit', 'review')
        peer.call(url, status=403)
        peer.call(url + '/download', params={'fileId': file_id}, status=403)
        advisor.compare(advisor.call(url))
        withdrawn = student.act(review, 'withdraw', 'draft')
        student.compare(withdrawn)
        advisor.call(url, status=403)
        advisor.call(url + '/download', params={'fileId': file_id}, status=403)
        advisor.call(url + '/approve', {'revision': review['revision']}, status=409)
        revised = student.act(withdrawn, 'save', 'draft', notes='已核对实验原始数据')
        review = student.act(revised, 'submit', 'review')
        review = admin.act(review, 'reassign', 'review', advisorUid='coadvisor', reason='换导师审核')
        advisor.call(url, status=403)
        coadvisor.web.headers['X-Lab-Paper-Operation'] = 'c' * 32
        returned = coadvisor.act(review, 'return', 'returned', reason='请补充实验条件')
        del coadvisor.web.headers['X-Lab-Paper-Operation']
        revised = student.act(returned, 'save', 'returned', notes='实验条件已补充')
        unfinished_upload(url, revised, student, admin, 'revise')
        simulate_unavailable_material(app, student, revised)
        previous = revised['version']
        revised = recover_revision(app, student, revised)
        check(revised['version'] == previous + 1, 'missing new version')
        review = student.act(revised, 'submit', 'review')
        print('PASS withdraw, saved revision, advisor reassignment, return and new version')

        queued = coadvisor.act(review, 'approve', 'queued')
        check(queued['number'], 'archive number missing')
        student.call(url + '/withdraw', {'revision': review['revision']}, status=409)
        for action in ('withdraw', 'save'):
            student.call(url + '/' + action, {'revision': queued['revision']}, status=409)
        if drill:
            from .paper_drill import interrupt_receive, verify_restore
            interrupt_receive(app, student, queued)
        receive(app, queued, receiver=receiver)
        archived = student.call(url)
        check(archived['state'] == 'archived' and archived['archivedAt'], 'receipt not shown')
        check(archived['number'] == queued['number'], 'changed archive number')
        check(archived['year'] == 2024 and archived['number'].startswith(f"LAB-{archived['archiveYear']}-"),
              'publication year changed on approval')
        student.compare(archived)
        student.call(url + '/save', {'revision': archived['revision'], 'notes': 'after'}, status=409)
        peer.call(url, status=403)
        print('PASS advisor approval, receipt, replay, read-only archive and exact export of three files')
        query = {'scope': 'mine', 'workflow': 'archived', 'search': '模型结果'}
        check([p['id'] for p in student.call('/papers', params=query)['items']] == [paper['id']], 'bad search')
        verify_exports(app, archived, admin, student, peer)
        if drill:
            verify_restore(app, student, archived, FILES)
        verify_bundles(app, archived, admin, student, FILES)
        admin.call('/assign', {'studentUid': 'student', 'advisorUids[]': ['coadvisor'], 'reason': '保留现导师'})

"""Diagnostic replay of the pinned R46 defects. Exit zero means replay completed only."""
import os, sys, requests, shutil, json, subprocess, re, hashlib
from pathlib import Path
sys.path.insert(0, str(Path(os.environ['C']) / 'deploy/platform/nextcloud/library'))
from integration_test import Case
c = Case(os.environ['QA'])
try:
    c.setup()
    print('setup')
    for name, src in [('lab_papers', os.environ['A']), ('portal_link', 'deploy/platform/nextcloud/portal_link')]:
        shutil.copytree(src, c.instance / 'nextcloud/apps' / name)
        print(c.occ('app:enable', name).stdout[:100])
    c.occ('app:disable', 'firstrunwizard')
    queue = c.root / 'queue'
    arc = c.root / 'arc'
    receipts = arc / 'receipts'
    for d in (queue, receipts):
        d.mkdir(parents=True)
    for k, v in [('v2_queue_root', queue), ('v2_receipt_root', receipts), ('student_group', 'lab-students'), ('teacher_group', 'advisors'), ('admin_group', 'archives')]:
        c.occ('config:app:set', 'lab_papers', k, '--value=' + str(v))
    c.occ('config:system:set', 'allow_user_to_change_display_name', '--value=false', '--type=boolean')
    for g, u in [('advisors', 'student2'), ('archives', 'admin')]:
        c.occ('group:add', g)
        c.occ('group:adduser', g, u)
    c.occ('group:removeuser', 'lab-students', 'student2')
    for u, n in [('student1', 'Student One'), ('student2', 'Teacher Two')]:
        c.occ('user:setting', u, 'settings', 'display_name', n)
        try:
            c.occ('user:profile', u, 'displayname', n)
        except Exception:
            pass
    base = c.base + '/index.php/apps/lab_papers'

    def login(u, pw):
        s = requests.Session()
        s.trust_env = False
        s.headers['Origin'] = c.base
        r = s.get(c.base + '/login', timeout=15)
        tok = re.search('data-requesttoken="([^"]+)"', r.text)[1]
        s.post(c.base + '/login', data={'user': u, 'password': pw, 'requesttoken': tok}, headers={'requesttoken': tok}, timeout=20)
        r = s.get(base + '/', timeout=15)
        print(u, 'page', r.status_code, 'portal', 'coder.lab.apple1ab.site/lab/' in r.text, 'resources', 'r46/workspace' in r.text)
        t = re.search('data-request-token="([^"]+)"', r.text)
        if not t:
            t = re.search('data-requesttoken="([^"]+)"', r.text)
        s.headers['requesttoken'] = t[1]
        return s
    a = login('admin', 'R45-Library-Temp-9x')
    s = login('student1', 'Tmp-Student1-9x')
    t = login('student2', 'Tmp-Student2-9x')

    def req(s, path, data=None):
        r = s.request('GET' if data is None else 'POST', base + '/api/v2' + path, data=data, timeout=15, headers={'Content-Type': 'application/octet-stream'} if isinstance(data, bytes) else {})
        print(path.split('?')[0], r.status_code)
        if 'json' in r.headers.get('content-type', ''):
            return r.json().get('data', {})
        return {}
    print('directory', req(a, '/directory'))
    req(a, '/assign', {'studentUid': 'student1', 'advisorUids[]': 'student2', 'reason': 'QA'})
    req(s, '/me')
    req(t, '/me')
    subprocess.run(['node', str(Path(__file__).with_name('ui.cjs'))], input=json.dumps(dict(base=base, cookies=s.cookies.get_dict())).encode(), timeout=60, check=True)
    p = req(s, '/papers', {'title': 'Sample', 'authors[]': 'Student One', 'advisorUid': 'student2'})
    url = '/papers/' + p['id']
    data = b'QA-file'
    x = req(s, url + '/files/init', {'path': '01-论文材料/example.pdf', 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
    up = x['uploadId']
    req(s, url + '/files/chunk?uploadId=' + up + '&offset=0', data)
    f = req(s, url + '/files/complete', {'uploadId': up})
    for suffix in ['/files/download', '/download']:
        r = s.get(base + '/api/v2' + url + suffix, params={'fileId': f['fileId']}, timeout=15)
        print(suffix, r.status_code, r.content == data)
    print('advisor draft read', bool(req(t, url)))
    p = req(s, url)
    p = req(s, url + '/submit', {'revision': p['revision']})
    p = req(t, url + '/approve', {'revision': p['revision']})
    print('state', p['state'])
    subprocess.run([sys.executable, 'deploy/platform/nextcloud/paper_archive/cli.py', '--queue-root', str(queue), '--archive-root', str(arc), '--cycle'])
    p = req(s, url)
    print('after W1', p['state'], p['actions'])
    rec = receipts / p['id'] / 'v1.json'
    if rec.exists():
        proof = json.loads(rec.read_text())
        print('time', proof['archivedAt'])
        from datetime import datetime, timezone
        proof['archivedAt'] = datetime.fromisoformat(proof['archivedAt']).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        rec.chmod(384)
        rec.write_text(json.dumps(proof))
        p = req(s, url)
        print('control timestamp only', p['state'], p['actions'])
    req(s, url + '/revise', {'revision': p['revision']})
    c.occ('group:removeuser', 'advisors', 'student2')
    print('role post change', req(t, '/me')['profile']['teacher'])
    print('former advisor read', bool(req(t, url)))
finally:
    c.cleanup()
sys.path.insert(0, 'deploy/platform/nextcloud/paper_archive/tests')
from test_archive import Tests, archive
fixture = Tests()
try:
    _, queue, store, _, _ = fixture.made('c' * 32)
    receiver = archive.ArchiveStore(queue, store)
    print(receiver.process_queue())
    f = receiver.receipt_path('c' * 32, 1)
    original = f.read_bytes()
    item = json.loads(original)
    item['totalBytes'] += 1
    f.chmod(384)
    f.write_text(json.dumps(item))
    print('wrong totalBytes', receiver.verify_archive())
    f.write_bytes(original)
    m = receiver.manifest_path('c' * 32, 1)
    m.rename(m.with_suffix('.missing'))
    print('lost manifest', receiver.verify_archive())
finally:
    fixture.tearDown()

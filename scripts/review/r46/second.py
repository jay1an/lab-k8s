"""Second R46 acceptance. Only local fixtures, disposable SQLite and loopback HTTP."""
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
    for k, v in [('v2_enabled','true'),('v2_queue_root', queue), ('v2_receipt_root', receipts), ('student_group', 'lab-students'), ('teacher_group', 'advisors'), ('admin_group', 'archives')]:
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

    failures = []
    def expect(label, condition):
        print('PASS' if condition else 'FAIL', label)
        if not condition:
            failures.append(label)

    def req(s, path, data=None):
        r = s.request('GET' if data is None else 'POST', base + '/api/v2' + path, data=data, timeout=15, headers={'Content-Type': 'application/octet-stream'} if isinstance(data, bytes) else {})
        req.status = r.status_code
        if r.status_code >= 400:
            print(path.split('?')[0], r.status_code, r.text[:110])
        if 'json' in r.headers.get('content-type', ''):
            return r.json().get('data', {})
        return {}
    expect("directory", len(req(a, "/directory")["items"]) >= 3)
    req(a, '/assign', {'studentUid':'student1','advisorUids[]':'student2','reason':'QA'})
    r = s.get(c.base + "/index.php/apps/portal_link/", allow_redirects=False, timeout=20)
    expect("portal", r.status_code == 303 and r.headers.get("Location") == "https://coder.lab.apple1ab.site/lab/")
    browser = Path(os.environ['A']) / 'tests/r46_ui/real-ui.cjs'
    sessions = {k: session.cookies.get_dict() for k, session in [('student',s),('teacher',t),('admin',a)]}
    result = subprocess.run(['node', str(browser)], timeout=180, env=dict(os.environ, BASE=c.base,
        SHOTS=str(c.root/'shots'), COOKIES=json.dumps(sessions)))
    expect('browser', result.returncode == 0)
    p = req(s, '/papers', {'notes':'数据和代码不适用','title': 'Sample', 'authors[]': 'Student One', 'advisorUid': 'student2'})
    url = '/papers/' + p['id']
    data = b'QA-file'
    x = req(s, url + '/files/init', {'path': '01-论文材料/example.pdf', 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
    up = x['uploadId']
    req(s, url + '/files/chunk?uploadId=' + up + '&offset=0', data)
    f = req(s, url + '/files/complete', {'uploadId': up})
    req(t, url)
    expect('private draft', req.status == 403)
    p = req(s, url)
    # Probe the payloads sent by the second-round workspace before using the canonical API.
    req(s, url+'/files/import', {'source':'personal','path':'example.pdf'})
    print('source/path import HTTP', req.status)
    req(s, url+'/submit', {'revision':p['revision']})
    print('notes-only HTTP', req.status)
    p = req(s, url+'/save', {'revision':p['revision'],'missingReasons[]':'数据和代码不适用'})
    p = req(s, url+'/submit', {'revision':p['revision']})
    expect('submit', p.get('state') == 'review')
    req(a, '/assign', {'studentUid':'student1','advisorUids':[],'reason':'reassign check'})
    req(t, url)
    expect('revoked binding', req.status == 403)
    req(a, url+'/reassign', {'advisorUid':'student2','reason':'qa unbound','revision':p['revision']})
    expect('reject unbound advisor', req.status in (400,403,409,422))
    req(a, '/assign', {'studentUid':'student1','advisorUids[]':'student2','reason':'restore'})
    p = req(s,url)
    p = req(t, url+'/approve', {'revision':p['revision']})
    expect('queue', p['state'] == 'queued')
    subprocess.run([sys.executable,'deploy/platform/nextcloud/paper_archive/cli.py','--queue-root',
                    str(queue),'--archive-root',str(arc),'--cycle'],check=True)
    p = req(s,url)
    expect('archive', p['state']=='archived' and 'revise' in p['actions'])
    job = req(a,'/exports',{})
    status = req(a,'/exports/'+job['id'])
    print('export fields', sorted(status.keys()))
    r = a.get(base+'/api/v2/exports/'+job['id']+'/download',timeout=20)
    expect('ledger', r.status_code == 200 and r.content.startswith(b'PK'))
    c.occ('group:removeuser','advisors','student2')
    req(t,url)
    expect('former advisor', req.status == 403)
    p = req(s,url+'/revise',{'revision':p['revision']})
    expect('revise', p.get('state')=='draft' and p.get('version')==2)

    # Distinct 1 MiB parts across the 100,000,000-byte offset boundary.
    unit = 1024 * 1024
    count = 101
    sha = hashlib.sha256()
    for i in range(count):
        sha.update(bytes([i])*unit)
    upload = req(s,url+'/files/init',{'path':'02-原始数据/test.bin','size':unit*count,'sha256':sha.hexdigest()})
    up = upload['uploadId']
    for i in range(count):
        part = req(s,url+'/files/chunk?uploadId='+up+'&offset='+str(i*unit),bytes([i])*unit)
        assert part['offset'] == (i+1)*unit
    record = req(s,url+'/files/complete',{'uploadId':up})
    expect('101 MiB digest', record.get('sha256') == sha.hexdigest())
    c.occ('group:removeuser','lab-students','student1')
    expect('revoked student list', not req(s,'/papers?scope=mine').get('items'))
    req(s,url+'/files/init',{'path':'02-原始数据/new.bin','size':42})
    expect('revoked student upload', req.status == 403)
    if failures:
        raise SystemExit('BLOCKED: ' + ', '.join(failures))
finally:
    c.cleanup()

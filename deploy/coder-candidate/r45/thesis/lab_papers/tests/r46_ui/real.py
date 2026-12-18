"""Isolated Nextcloud 34 + Chromium check for W4 R46. Uses git-archived W2/W3 test refs only."""
import os, sys, shutil, subprocess, re, json, tempfile, requests
from pathlib import Path
ROOT=Path(__file__).resolve().parents[7]
C=Path(os.environ.get('C', str(ROOT)))
if not (C/'deploy/platform/nextcloud/library/integration_test.py').exists():
    C=Path('/home/jay1an/coder/development')
QA=Path(os.environ.get('QA', str(C/'target/review-r45.Q8MXYK2w')))
sys.path.insert(0,str(C/'deploy/platform/nextcloud/library'))
from integration_test import Case
A=Path(__file__).resolve().parents[2]
P=ROOT/'deploy/platform/nextcloud/portal_link'
c=Case(QA)
try:
    c.setup()
    stage=Path(tempfile.mkdtemp(dir=c.root))
    for ref,path in [('edf4186b','deploy/coder-candidate/r45/thesis/lab_papers')]:
        with subprocess.Popen(['git','archive',ref,path],cwd=C,stdout=subprocess.PIPE) as src:
            subprocess.run(['tar','-x','-C',str(stage)],stdin=src.stdout,check=True)
    app=c.instance/'nextcloud/apps/lab_papers'
    shutil.copytree(stage/'deploy/coder-candidate/r45/thesis/lab_papers',app,dirs_exist_ok=True)
    shutil.copytree(A,app,dirs_exist_ok=True)
    shutil.copytree(P,c.instance/'nextcloud/apps/portal_link')
    c.occ('app:enable','portal_link'); c.occ('app:enable','lab_papers'); c.occ('app:disable','firstrunwizard')
    (c.root/'queue').mkdir(); (c.root/'arc/receipts').mkdir(parents=True)
    for k,v in [('v2_queue_root',c.root/'queue'),('v2_receipt_root',c.root/'arc/receipts'),('student_group','lab-students'),('teacher_group','advisors'),('admin_group','archives'),('v2_enabled','true')]:
        c.occ('config:app:set','lab_papers',k,'--value='+str(v))
    c.occ('config:system:set','allow_user_to_change_display_name','--value=false','--type=boolean')
    for g in ('advisors','archives'): c.occ('group:add',g)
    c.occ('group:adduser','advisors','student2'); c.occ('group:adduser','archives','admin'); c.occ('group:removeuser','lab-students','student2')
    c.occ('user:setting','student1','theming','enabled-themes','["default","dark"]')
    for u,n in [('student1','Student One'),('student2','Teacher Two'),('admin','Admin User')]:
        c.occ('user:setting',u,'settings','display_name',n)
        try: c.occ('user:profile',u,'displayname',n)
        except Exception: pass
    def login(u,pw):
        s=requests.Session(); s.trust_env=False; s.headers['Origin']=c.base
        r=s.get(c.base+'/login',timeout=20); tok=re.search('data-requesttoken="([^"]+)"',r.text)[1]
        s.post(c.base+'/login',data={'user':u,'password':pw,'requesttoken':tok},headers={'requesttoken':tok},timeout=20)
        r=s.get(c.base+'/index.php/apps/lab_papers/',timeout=20); assert r.status_code==200 and 'lab-papers-r46' in r.text, 'workspace page failed'
        tok=re.search('data-request-token="([^"]+)"',r.text) or re.search('data-requesttoken="([^"]+)"',r.text)
        s.headers['requesttoken']=tok[1]
        return s
    admin=login('admin','R45-Library-Temp-9x'); student=login('student1','Tmp-Student1-9x'); teacher=login('student2','Tmp-Student2-9x')
    srcfile=c.root/'import-personal.txt'; srcfile.write_text('personal-import')
    print('mkcol',c.dav('student1','Tmp-Student1-9x','MKCOL','/remote.php/dav/files/student1/Documents'),flush=True)
    print('put',c.dav('student1','Tmp-Student1-9x','PUT','/remote.php/dav/files/student1/Documents/import-personal.txt',data=srcfile),flush=True)
    r=admin.post(c.base+'/index.php/apps/lab_papers/api/v2/assign',data={'studentUid':'student1','advisorUids[]':'student2','reason':'QA'},timeout=20)
    assert r.status_code==200,('assign failed',r.status_code,r.text[:200])
    rr=student.get(c.base+'/index.php/apps/portal_link/',allow_redirects=False,timeout=20)
    assert rr.status_code in (302,303) and rr.headers.get('Location')=='https://coder.lab.apple1ab.site/lab/', ('portal redirect',rr.status_code,rr.headers.get('Location'))
    print('portal fixed redirect PASS',flush=True)
    cookies={k:s.cookies.get_dict() for k,s in [('student',student),('teacher',teacher),('admin',admin)]}
    env=dict(os.environ, NODE_PATH=str(C/'target/sso-browser.VJsZ5H3b/node_modules'), COOKIES=json.dumps(cookies), BASE=c.base, SHOTS='/home/jay1an/coder/target/r48-papers', ADMIN_PASS='R45-Library-Temp-9x', STUDENT_PASS='Tmp-Student1-9x', TEACHER_PASS='Tmp-Student2-9x', W4_VISUAL='1')
    import time as _time
    _t0=_time.monotonic()
    rc=subprocess.run([str(C.parent/'tools/bin/node'),str(Path(__file__).with_name('real-ui.cjs'))],env=env,timeout=360).returncode
    print('real-ui elapsed %.1fs' % (_time.monotonic()-_t0),flush=True)
    raise SystemExit(rc)
finally:
    c.cleanup()

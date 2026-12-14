import json, os, subprocess, sys, tempfile, time, unittest, urllib.request, urllib.error, urllib.parse
from pathlib import Path

HERE = Path(__file__).parent
class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); d=Path(self.tmp.name); self.data=d/"data"; self.data.mkdir()
        self.users=d/"users.json"
        self.users.write_text(json.dumps({
            "s1": {"id":"student-1","groups":["/lab-students"]},
            "s1app": {"id":"student-1","groups":["/lab-students"]},
            "s2": {"id":"student-2","groups":["/lab-students"]},
            "teacher": {"id":"teacher-1","groups":["/lab-teachers"]},
            "admin": {"id":"admin-1","groups":["/lab-teachers","/lab-library-admins","/lab-nextcloud-admins"]},
            "platform": {"id":"platform-1","groups":["/lab-platform-admins"]},
        }))
        self.p=subprocess.Popen([sys.executable,str(HERE/"workflow.py"),"--data",str(self.data),"--users",str(self.users)],stdout=subprocess.PIPE,text=True)
        self.port=int(self.p.stdout.readline()); self.base=f"http://127.0.0.1:{self.port}"
    def tearDown(self):
        self.p.terminate(); self.p.wait(timeout=5); self.tmp.cleanup()
    def req(self,method,path,token,body=None):
        r=urllib.request.Request(self.base+path,data=body,method=method,headers={"Authorization":"Bearer "+token})
        try:
            with urllib.request.urlopen(r,timeout=5) as x: return x.status,x.read()
        except urllib.error.HTTPError as e: return e.code,e.read()
    def test_student_isolation_teacher_and_archive(self):
        self.assertEqual(self.req("PUT","/dav/theses/student-1/a.pdf","s1",b"one")[0],201)
        self.assertEqual(self.req("PUT","/dav/theses/student-2/b.pdf","s2",b"two")[0],201)
        self.assertEqual(self.req("GET","/dav/theses/student-1/a.pdf","s1")[0],200)
        self.assertEqual(self.req("GET","/dav/theses/student-2/b.pdf","s1")[0],403)
        code,body=self.req("PROPFIND","/dav/theses","s1"); self.assertEqual(code,207); self.assertIn(b"student-1",body); self.assertNotIn(b"student-2",body)
        self.assertEqual(self.req("DELETE","/dav/theses/student-1/a.pdf","s1")[0],403)
        self.assertEqual(self.req("PUT","/dav/theses/student-2/x.pdf","teacher",b"x")[0],403)
        self.assertEqual(self.req("GET","/theses","s1")[0],200)
        self.assertEqual(self.req("GET","/theses","platform")[0],403)
        self.assertEqual(self.req("GET","/teacher","admin")[0],200)
        self.assertEqual(self.req("POST","/teacher/student-1/archive","s1")[0],403)
        self.assertEqual(self.req("POST","/teacher/student-1/archive","platform")[0],403)
        code,body=self.req("POST","/teacher/student-1/archive","teacher"); self.assertIn(code,(202,200))
        recv=self.data/"archive-receive"/"student-1"; self.assertTrue((recv/"a.pdf").exists()); self.assertEqual(json.loads((recv/"MANIFEST.json").read_text())["state"],"QUEUED_FOR_WATCHER")
        self.assertEqual(self.req("POST","/teacher/student-1/archive","teacher")[0],200)
        # A later file is a different version; it must not mutate the first batch.
        self.assertEqual(self.req("PUT","/dav/theses/student-1/b.pdf","s1",b"two")[0],201)
        self.assertEqual(self.req("POST","/teacher/student-1/archive","teacher")[0],409)
        self.assertFalse((recv/"b.pdf").exists())
        self.assertEqual(self.req("PUT","/dav/theses/student-1/a.pdf","s1",b"changed")[0],409)
        self.assertFalse((self.data/"archive-final").exists())
    def test_reserved_and_unicode_names(self):
        for name in ["MANIFEST.json"]:
            self.assertEqual(self.req("PUT","/dav/theses/student-1/"+urllib.parse.quote(name, safe=""),"s1",b"x")[0],409)
        for name in ["论文 空格#.pdf","a#b.pdf"]:
            self.assertEqual(self.req("PUT","/dav/theses/student-1/"+urllib.parse.quote(name, safe=""),"s1",b"bytes")[0],201)
            self.assertEqual(self.req("GET","/dav/theses/student-1/"+urllib.parse.quote(name, safe=""),"s1")[1],b"bytes")
        self.assertEqual(self.req("POST","/teacher/student-1/archive","teacher")[0],202)
    def test_revocation_old_session_and_app_password(self):
        self.req("PUT","/dav/theses/student-1/a.pdf","s1",b"one")
        u=json.loads(self.users.read_text()); u["s1"]["groups"]=[]; u["s1app"]["groups"]=[]; self.users.write_text(json.dumps(u))
        self.assertEqual(self.req("GET","/dav/theses/student-1/a.pdf","s1")[0],403)
        self.assertEqual(self.req("GET","/dav/theses/student-1/a.pdf","s1app")[0],403)
        self.assertEqual(self.req("GET","/theses","s1")[0],403)
    def test_failed_archive_retry(self):
        self.req("PUT","/dav/theses/student-1/a.pdf","s1",b"one")
        parent=self.data/"archive-receive"; parent.mkdir(); old=parent.stat().st_mode; os.chmod(parent,0o500)
        try:
            self.assertEqual(self.req("POST","/teacher/student-1/archive","teacher")[0],503)
        finally:
            os.chmod(parent,0o700)
        self.assertIn(self.req("POST","/teacher/student-1/archive","teacher")[0],(202,200))

if __name__=="__main__": unittest.main()

class Concurrent(T):
    def test_concurrent_archive(self):
        from concurrent.futures import ThreadPoolExecutor
        self.assertEqual(self.req("PUT","/dav/theses/student-1/a.pdf","s1",b"one")[0],201)
        with ThreadPoolExecutor(max_workers=2) as ex:
            codes=list(ex.map(lambda _: self.req("POST","/teacher/student-1/archive","teacher")[0], range(2)))
        self.assertEqual(sorted(codes),[200,202])
        root=self.data/"archive-receive"/"student-1"
        self.assertEqual(sorted(p.name for p in root.iterdir()),["MANIFEST.json","a.pdf"])

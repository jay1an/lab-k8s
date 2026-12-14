import concurrent.futures, importlib.util, json, os, pathlib, shutil, stat, sys, tempfile, time, unittest
from unittest import mock
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("publisher", HERE/"publisher.py")
pub=importlib.util.module_from_spec(spec); spec.loader.exec_module(pub)

class Fixture:
    def __init__(self):
        self.root=pathlib.Path(tempfile.mkdtemp())
        self.inbox=self.root/"inbox"; self.nas=self.root/"nas"; self.state=self.root/"state"
        self.nas.mkdir(); (self.nas/"datasets").mkdir(); (self.nas/"models").mkdir(); (self.nas/".staging").mkdir()
        for uid in ("u1","u2"):
            p=self.inbox/uid/"files"/"Library Uploads"
            (p/"datasets").mkdir(parents=True); (p/"models").mkdir(); (p/"papers").mkdir()
        self.maker=self.make_publisher(["u1","u2"])
    def make_publisher(self, users, **kw):
        kw.setdefault('settle_seconds', 0)
        return pub.Publisher(self.inbox,self.nas,self.nas/".staging",self.state,users,**kw)
    def put(self, uid, library, relative, data):
        path=self.inbox/uid/"files"/"Library Uploads"/library/relative
        path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(data); return path

class Tests(unittest.TestCase):
    def test_publish_nested_and_readback(self):
        f=Fixture(); source=f.put("u1","datasets","a/b/new.bin",b"new-bytes")
        result=f.maker.process()
        target=f.nas/"datasets"/"a"/"b"/"new.bin"
        self.assertEqual(result["published"],1); self.assertEqual(target.read_bytes(),b"new-bytes")
        self.assertEqual(source.read_bytes(),b"new-bytes")
        self.assertEqual(f.maker.process()["already-published"],1)
        self.assertEqual(target.read_bytes(),b"new-bytes")

    def test_conflict_preserves_existing_and_source(self):
        f=Fixture(); old=f.nas/"datasets"/"same.txt"; old.write_bytes(b"old")
        source=f.put("u1","datasets","same.txt",b"new")
        result=f.maker.process(); self.assertEqual(result["conflict"],1)
        self.assertEqual(old.read_bytes(),b"old"); self.assertEqual(source.read_bytes(),b"new")
        self.assertIn("conflict", json.dumps(f.maker.state))
        # source change still cannot overwrite
        source.write_bytes(b"newer"); self.assertEqual(f.maker.process()["conflict"],1)
        self.assertEqual(old.read_bytes(),b"old")

    def test_concurrent_same_name_one_wins(self):
        f=Fixture(); f.put("u1","datasets","race.bin",b"one"); f.put("u2","datasets","race.bin",b"two")
        publishers=[f.make_publisher(["u1"]),f.make_publisher(["u2"])]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda p: p.process(), publishers))
        target=f.nas/"datasets"/"race.bin"
        self.assertIn(target.read_bytes(),(b"one",b"two"))
        self.assertEqual(sum(r["published"] for r in results),1)
        self.assertEqual(sum(r["conflict"] for r in results),1)
        self.assertTrue((f.inbox/"u1"/"files"/"Library Uploads"/"datasets"/"race.bin").exists())
        self.assertTrue((f.inbox/"u2"/"files"/"Library Uploads"/"datasets"/"race.bin").exists())

    def test_partial_hidden_symlink_and_papers_ignored(self):
        f=Fixture(); f.put("u1","datasets","partial.bin.part",b"partial")
        hidden=f.put("u1","datasets","sub/.hidden",b"hidden"); hidden.parent.mkdir(parents=True,exist_ok=True)
        os.symlink("/etc/hostname", f.inbox/"u1"/"files"/"Library Uploads"/"datasets"/"link.bin")
        f.put("u1","papers","paper.pdf",b"paper")
        result=f.maker.process()
        self.assertEqual(result["published"],0)
        self.assertFalse((f.nas/"datasets"/"partial.bin.part").exists())
        self.assertFalse((f.nas/"datasets"/"link.bin").exists())
        self.assertFalse((f.nas/"datasets"/"paper.pdf").exists())

    def test_settle_waits_for_stable_file(self):
        f=Fixture(); source=f.put("u1","models","m.bin",b"m")
        old=time.time()-100; os.utime(source,(old,old))
        p=f.make_publisher(["u1"],settle_seconds=10)
        self.assertEqual(p.process()["published"],0)
        self.assertEqual(p.process()["published"],1)

    def test_error_then_retry(self):
        f=Fixture(); f.put("u1","datasets","retry.bin",b"r")
        real=f.maker._copy_to_staging
        calls={"n":0}
        def fail_once(*args,**kw):
            calls["n"]+=1
            if calls["n"]==1: raise OSError("transient")
            return real(*args,**kw)
        with mock.patch.object(f.maker,"_copy_to_staging",side_effect=fail_once):
            self.assertEqual(f.maker.process()["error"],1)
            self.assertEqual(f.maker.process()["published"],1)
        self.assertEqual((f.nas/"datasets"/"retry.bin").read_bytes(),b"r")

    def test_refresh_hook_runs_after_publish(self):
        f=Fixture(); f.put("u1","datasets","refresh.bin",b"r")
        marker=f.root/"refresh-marker"
        p=f.make_publisher(["u1"],refresh_command=["python3","-c","open(%r,'w').write('ok')"%str(marker)])
        self.assertEqual(p.process()["published"],1)
        self.assertEqual(marker.read_text(),"ok")


    def test_refresh_failure_retried_across_restart_and_then_idle(self):
        f=Fixture(); f.put("u1","datasets","item",b"done")
        marker=f.root/"attempts"
        hook=[sys.executable,"-c","""
from pathlib import Path
import sys
p=Path(sys.argv[1]); p.write_text((p.read_text() if p.exists() else '')+'x')
sys.exit(int(len(p.read_text())==1))
""",str(marker)]
        first=f.make_publisher(["u1"],refresh_command=hook)
        first.process(); self.assertEqual(marker.read_text(),"x")
        second=f.make_publisher(["u1"],refresh_command=hook)
        second.process(); self.assertEqual(marker.read_text(),"xx")
        third=f.make_publisher(["u1"],refresh_command=hook)
        third.process(); self.assertEqual(marker.read_text(),"xx")
        self.assertEqual((f.nas/"datasets"/"item").read_bytes(),b"done")

    def test_refresh_timeout_persists_and_retries(self):
        f=Fixture(); f.put("u1","datasets","item",b"done")
        first=f.make_publisher(["u1"],refresh_command=[sys.executable,"-c","import time; time.sleep(1)"],refresh_timeout=0.1)
        self.assertEqual(first.process()["refresh_failed"],1)
        self.assertTrue(first.pending_refresh)
        marker=f.root/"ok-refresh"
        second=f.make_publisher(["u1"],refresh_command=[sys.executable,"-c","open(%r,'w').write('ok')"%str(marker)])
        second.process(); self.assertEqual(marker.read_text(),"ok")
        self.assertFalse(second.pending_refresh)

    def test_source_change_during_copy_is_not_published(self):
        f=Fixture(); source=f.put("u1","datasets","changed.bin",b"first")
        real=f.maker._copy_to_staging
        def mutate(path,*args,**kw):
            temp,digest=real(path,*args,**kw)
            path.write_bytes(b"changed-after-copy")
            return temp,digest
        with mock.patch.object(f.maker,"_copy_to_staging",side_effect=mutate):
            result=f.maker.process()
        self.assertEqual(result["published"],0); self.assertEqual(result["error"],1)
        self.assertFalse((f.nas/"datasets"/"changed.bin").exists())
        self.assertEqual(list((f.nas/".staging").iterdir()),[])

    def test_group_membership_revocation_stops_publishing(self):
        f=Fixture(); members=f.root/"members.json"; members.write_text(json.dumps({"lab-students": ["u1"]}))
        script=f.root/"members.py"
        script.write_text("import json,sys;print(json.dumps(json.load(open(sys.argv[1]))))")
        command=[sys.executable,str(script),str(members)]
        p=f.make_publisher([],submit_members_command=command,submit_group="lab-students")
        f.put("u1","datasets","first.bin",b"first")
        self.assertEqual(p.process()["published"],1)
        members.write_text("{}")
        f.put("u1","datasets","after-revoke.bin",b"after")
        p2=f.make_publisher([],submit_members_command=command,submit_group="lab-students")
        self.assertEqual(p2.process()["published"],0)
        self.assertFalse((f.nas/"datasets"/"after-revoke.bin").exists())

    def test_published_file_and_directory_are_readable(self):
        f=Fixture(); f.put("u1","datasets","readable/file.bin",b"read")
        f.maker.process()
        target=f.nas/"datasets"/"readable"/"file.bin"
        self.assertEqual(stat.S_IMODE(target.stat().st_mode),0o644)
        self.assertEqual(stat.S_IMODE(target.parent.stat().st_mode),0o755)
        self.assertEqual(target.read_bytes(),b"read")

    def test_pending_refresh_survives_auth_failure_and_empty_group(self):
        f=Fixture(); f.put("u1","datasets","item",b"done")
        first=f.make_publisher(["u1"],refresh_command=[sys.executable,"-c","import time; time.sleep(1)"],refresh_timeout=0.1)
        first.process(); self.assertTrue(first.pending_refresh)
        # empty group command: publishing stops, but pending refresh still runs and clears.
        members=f.root/"members.json"; members.write_text("{}")
        script=f.root/"members.py"; script.write_text("import json,sys;print(json.dumps(json.load(open(sys.argv[1]))))")
        marker=f.root/"retry-ok"
        second=f.make_publisher([],submit_members_command=[sys.executable,str(script),str(members)],submit_group="lab-students",
                                refresh_command=[sys.executable,"-c","open(%r,'w').write('ok')"%str(marker)])
        f.put("u1","datasets","blocked.bin",b"blocked")
        result=second.process()
        self.assertEqual(result["published"],0)
        self.assertFalse((f.nas/"datasets"/"blocked.bin").exists())
        self.assertEqual(marker.read_text(),"ok")
        self.assertFalse(second.pending_refresh)
        # recovery: membership returns, new upload publishes; successful refresh does not idle.
        members.write_text(json.dumps({"lab-students":["u1"]}))
        third=f.make_publisher([],submit_members_command=[sys.executable,str(script),str(members)],submit_group="lab-students",
                               refresh_command=[sys.executable,"-c","open(%r,'a').write('x')"%str(marker)])
        self.assertEqual(third.process()["published"],1)
        self.assertEqual((f.nas/"datasets"/"blocked.bin").read_bytes(),b"blocked")
        before=marker.read_text(); fourth=f.make_publisher([],submit_members_command=[sys.executable,str(script),str(members)],submit_group="lab-students",
                                                              refresh_command=[sys.executable,"-c","open(%r,'a').write('x')"%str(marker)])
        fourth.process(); self.assertEqual(marker.read_text(),before)

    def test_stale_preconstructed_instance_reloads_pending_refresh(self):
        f=Fixture(); f.put("u1","datasets","item",b"done")
        marker=f.root/"attempts"
        hook=[sys.executable,"-c","""
from pathlib import Path
import sys
p=Path(sys.argv[1]); p.write_text((p.read_text() if p.exists() else '')+'x')
sys.exit(int(len(p.read_text())==1))
""",str(marker)]
        first=f.make_publisher(["u1"],refresh_command=hook)
        second=f.make_publisher(["u1"],refresh_command=hook)  # constructed before first writes state
        first.process(); self.assertEqual(marker.read_text(),"x")
        second.process(); self.assertEqual(marker.read_text(),"xx")
        self.assertEqual((f.nas/"datasets"/"item").read_bytes(),b"done")

    def test_conflict_result_is_private_and_contains_no_paths(self):
        f=Fixture(); target=f.nas/"datasets"/"same.txt"; target.write_bytes(b"old")
        source=f.put("u1","datasets","same.txt",b"new")
        self.assertEqual(f.maker.process()["conflict"],1)
        result=f.inbox/"u1"/"files"/"Library Uploads"/"results"/"datasets"/"same.txt.json"
        doc=json.loads(result.read_text())
        self.assertEqual(doc["status"],"conflict"); self.assertEqual(doc["path"],"same.txt")
        self.assertNotIn(str(f.root),result.read_text()); self.assertNotIn("u2",result.read_text())
        self.assertEqual(target.read_bytes(),b"old"); self.assertEqual(source.read_bytes(),b"new")

if __name__ == "__main__":
    unittest.main()

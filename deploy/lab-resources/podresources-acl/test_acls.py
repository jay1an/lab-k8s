import importlib.util, json, os, pathlib, socket, stat, tempfile, unittest
import subprocess
import sys
from types import SimpleNamespace
from unittest import mock
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("acl", HERE/"podresources-acl.py")
acl=importlib.util.module_from_spec(spec); spec.loader.exec_module(acl)
GROUP=SimpleNamespace(gr_gid=63001, gr_name="lab-gpu-collector")

class Tests(unittest.TestCase):
    def setUp(self):
        self.d=pathlib.Path(tempfile.mkdtemp()); self.dir=self.d/"pod-resources"; self.dir.mkdir(); os.chmod(self.dir,0o750)
        self.state_path=self.d/"state.json"; self.state={}; self.acl_calls=[]
        def make_socket(path):
            s=socket.socket(socket.AF_UNIX); s.bind(str(path)); s.listen(1); os.chmod(path,0o755); return s
        self.make_socket=make_socket
        self.sock=self.dir/"kubelet.sock"; self.bound=self.make_socket(self.sock)
        def inspect(path):
            st=os.lstat(path)
            return {"path":str(path),"uid":0,"gid":0,"mode":oct(stat.S_IMODE(st.st_mode)),
                    "dev":st.st_dev,"ino":st.st_ino,"ctime_ns":st.st_ctime_ns,"is_symlink":stat.S_ISLNK(st.st_mode),
                    "is_dir":stat.S_ISDIR(st.st_mode),"is_socket":stat.S_ISSOCK(st.st_mode)}
        def fake(args,data=None):
            if str(args[0]).endswith("getfacl"):
                path=str(args[-1]); st=self.state.get(path,{"group":{},"mask":None})
                lines=["# file: "+path]
                for gid,perm in st.get("group",{}).items(): lines.append(f"group:{gid}:{perm}")
                if st.get("mask") is not None: lines.append("mask::"+st["mask"])
                if st.get("effective"): lines[-1] += "\t#effective:"+st["effective"]
                return SimpleNamespace(returncode=0,stdout="\n".join(lines)+"\n",stderr="")
            if str(args[0]).endswith("setfacl"):
                self.acl_calls.append(list(args))
                path=str(args[-1])
                if args[1]=="--restore=-":
                    for line in (data or "").splitlines():
                        if line.startswith("# file: "): path=line.split("# file: ",1)[1].strip(); break
                    self.state[path]={"group":{},"mask":None}
                    for line in (data or "").splitlines():
                        if line.startswith("group:"):
                            _,gid,perm=line.strip().split(":"); self.state[path]["group"][gid]=perm
                        if line.startswith("mask::"): self.state[path]["mask"]=line.split("::")[1]
                    return SimpleNamespace(returncode=0,stdout="",stderr="")
                self.state.setdefault(path,{"group":{},"mask":None})
                if args[1]=="-m":
                    gid,perm=args[2].split(":")[1:]; self.state[path]["group"][gid]=perm
                    self.state[path]["mask"]="rwx" if path==str(self.sock) else "r-x"
                elif args[1]=="-x":
                    self.state[path]["group"].pop(args[2].split(":")[1],None)
                return SimpleNamespace(returncode=0,stdout="",stderr="")
            return SimpleNamespace(returncode=1,stdout="",stderr="")
        self.patches=[mock.patch.object(acl,"DIR",str(self.dir)),mock.patch.object(acl,"SOCKET",str(self.sock)),
                      mock.patch.object(acl,"STATE",str(self.state_path)),mock.patch.object(acl,"ACL_BIN","setfacl"),
                      mock.patch.object(acl,"GETFACL_BIN","getfacl"),mock.patch.object(acl,"run",side_effect=fake),
                      mock.patch.object(acl.os,"geteuid",return_value=0),mock.patch.object(acl,"inspect",side_effect=inspect),
                      mock.patch.object(acl.grp,"getgrgid",return_value=GROUP)]
        for p in self.patches: p.start()
        self.addCleanup(self.teardown)
    def teardown(self):
        for p in reversed(self.patches): p.stop()
        self.bound.close()
    def test_effective_comment_and_group_validation(self):
        gid=63001; self.state[str(self.sock)]={"group":{str(gid):"rwx"},"mask":"r-x","effective":"r-x"}
        self.assertEqual(acl.acl_effective(str(self.sock),gid),"r-x")
        self.assertFalse(acl.has_effective(str(self.sock),gid,"rwx"))
        with mock.patch.object(acl.grp,"getgrgid",return_value=SimpleNamespace(gr_gid=gid,gr_name="other")):
            with self.assertRaises(SystemExit): acl.preflight(gid)
    def test_revoke_restores_dir_when_socket_missing_and_protects_new(self):
        gid=63001; acl.apply(gid)
        self.assertTrue(self.state_path.exists())
        self.bound.close(); self.sock.unlink(); acl.revoke(gid)
        self.assertNotIn(str(gid),self.state.get(str(self.dir),{}).get("group",{}))
        self.assertEqual(self.state.get(str(self.dir),{}).get("mask"),None)
        # New socket after revoke: create it, apply, replace it; revoke must only remove group from new one.
        self.bound=self.make_socket(self.sock); acl.apply(gid)
        self.bound.close(); self.sock.unlink(); self.bound=self.make_socket(self.sock)
        self.state[str(self.sock)]={"group":{"63001":"rwx","999":"r--"},"mask":None}
        acl.revoke(gid)
        self.assertIn(str(gid),self.state[str(self.sock)]["group"])
        self.assertIn("999",self.state[str(self.sock)]["group"])
        self.assertNotIn(str(gid),self.state[str(self.dir)]["group"])
    def test_save_failure_changes_nothing(self):
        gid=63001
        with mock.patch.object(acl,"save_state",side_effect=SystemExit("state write failed")):
            with self.assertRaises(SystemExit): acl.apply(gid)
        self.assertEqual(self.acl_calls,[])
        self.assertEqual(self.state,{})
        self.assertFalse(self.state_path.exists())

    def test_post_grant_state_oserror_restores_both_and_cleans_backup(self):
        gid=63001
        before={path:acl.acl_text(path) for path in (acl.DIR,acl.SOCKET)}
        real=acl.save_state
        def fail_second(gid,originals,identity):
            if identity is not None:
                raise OSError("simulated final state write failure")
            return real(gid,originals,identity)
        with mock.patch.object(acl,"save_state",side_effect=fail_second):
            with self.assertRaises(SystemExit): acl.apply(gid)
        after={path:acl.acl_text(path) for path in (acl.DIR,acl.SOCKET)}
        self.assertEqual(after,before)
        self.assertFalse(self.state_path.exists())

    def test_duplicate_apply_preserves_first_backup(self):
        gid=63001; acl.apply(gid); backup=self.state_path.read_text()
        calls=len(self.acl_calls)
        with self.assertRaises(SystemExit): acl.apply(gid)
        self.assertEqual(self.state_path.read_text(),backup)
        self.assertEqual(len(self.acl_calls),calls)

    def test_second_change_failure_restores_dir(self):
        original={"group":{},"mask":None}; self.state[str(self.dir)]=dict(original)
        # fail socket ACL mutation, after directory success
        orig_run=acl.run
        def flaky(args,data=None):
            if str(args[0]).endswith("setfacl") and args[1]=="-m" and str(args[-1])==str(self.sock):
                return SimpleNamespace(returncode=1,stdout="",stderr="synthetic")
            return orig_run(args,data)
        with mock.patch.object(acl,"run",side_effect=flaky):
            with self.assertRaises(SystemExit): acl.apply(63001)
        self.assertNotIn("63001",self.state.get(str(self.dir),{}).get("group",{}))
        self.assertFalse(self.state_path.exists())
class CLITests(unittest.TestCase):
    def test_cli_invokes_argument_parser(self):
        cli = [sys.executable, str(HERE / "podresources-acl.py")]
        result = subprocess.run([*cli, "--help"], capture_output=True, text=True, check=True)
        self.assertIn("{check,apply,revoke}", result.stdout)

        result = subprocess.run([*cli, "invalid-action"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid choice", result.stderr)


if __name__=="__main__": unittest.main()

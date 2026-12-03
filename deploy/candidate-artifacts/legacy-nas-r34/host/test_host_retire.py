import importlib.util, json, os, pathlib, subprocess, tempfile, unittest
from unittest import mock
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("host_retire", HERE/"host_retire.py")
hr=importlib.util.module_from_spec(spec); spec.loader.exec_module(hr)

class Args:
    def __init__(self, **kw): self.__dict__.update(kw)

def reg(path, users):
    path.write_text(json.dumps({"version":1,"users":users})); return str(path)

class Tests(unittest.TestCase):
    def test_observe_plan_merges_and_removes_only_admin(self):
        d=pathlib.Path(tempfile.mkdtemp()); other={"project_id":1,"binding":{"volume":"keep"}}
        lh=reg(d/"lh.json",{hr.ADMIN:{"project_id":9,"binding":{"volume":hr.PV}},"other":other})
        nfs=reg(d/"nfs.json",{hr.ADMIN:{"binding":{}},"other":other})
        plan=hr.observe_plan(Args(registry_longhorn=lh,registry_nfs=nfs))
        self.assertEqual(plan["add_binding"]["namespace"],hr.NAMESPACE)
        self.assertEqual(plan["add_binding"]["claim"],hr.CLAIM)
        self.assertEqual(plan["add_binding"]["volume"],hr.PV)
        self.assertEqual(plan["preserved_users"],1)

    def test_archive_copy_metadata_hidden_and_readback(self):
        d=pathlib.Path(tempfile.mkdtemp()); src=d/"src"; tgt=d/"tgt"; src.mkdir()
        (src/"a.txt").write_text("alpha"); (src/".hidden").write_text("h")
        (src/"sub").mkdir(); (src/"sub"/"b.bin").write_bytes(b"\x00\x01")
        os.symlink("a.txt",src/"link")
        args=Args(source=str(src),target=str(tgt))
        plan=hr.archive_plan(args)
        hr.copy_archive(args.source,args.target)
        self.assertEqual((tgt/"a.txt").read_text(),"alpha")
        self.assertEqual((tgt/".hidden").read_text(),"h")
        self.assertTrue((tgt/"link").is_symlink())
        self.assertEqual(plan["items"],5)

    def test_archive_rejects_nonempty_and_escape(self):
        d=pathlib.Path(tempfile.mkdtemp()); src=d/"src"; tgt=d/"tgt"; src.mkdir(); tgt.mkdir()
        (tgt/"x").write_text("x")
        with self.assertRaises(SystemExit): hr.archive_plan(Args(source=str(src),target=str(tgt)))
        src2=d/"src2"; src2.mkdir(); outside=d/"outside"; outside.write_text("o")
        os.symlink(outside,src2/"bad")
        with self.assertRaises(SystemExit): hr.archive_plan(Args(source=str(src2),target=str(d/"t2")))

    def test_archive_rejects_wrong_data_uuid(self):
        d=pathlib.Path(tempfile.mkdtemp()); src=d/"src"; src.mkdir(); (src/"x").write_text("x")
        args=Args(source=hr.ARCHIVE_SOURCE,target=str(d/"platform-backup/legacy-control-r34"))
        def fake(argv, **kw):
            from types import SimpleNamespace
            if argv[:2]==["findmnt","-n"] and "UUID" in argv:
                return SimpleNamespace(returncode=0,stdout="wrong-uuid\n",stderr="")
            return SimpleNamespace(returncode=0,stdout="/dev/sda1\n",stderr="")
        with mock.patch.object(hr.os,"geteuid",return_value=0), mock.patch.object(hr,"_run",side_effect=fake):
            with self.assertRaises(SystemExit): hr.archive_execute(args)

    def test_retire_execute_control_actions(self):
        d=pathlib.Path(tempfile.mkdtemp()); exports=d/"exports"; exports.write_text("/data/lab-longhorn-backup "+hr.ADMIN32+"\n/data/keep keep\n")
        target=d/"users"/hr.ADMIN32/"home"; target.mkdir(parents=True)
        evidence={k:True for k in hr.EVIDENCE}
        evidence.update(role="control", stop_units=["lab-nas-legacy-address.service"],
                        delete_whitelist=[str(target)], exports_fragment=str(exports),
                        export_paths=["/data/lab-longhorn-backup"])
        ep=d/"ev.json"; ep.write_text(json.dumps(evidence))
        class R:
            returncode=0; stdout="inactive"; stderr=""
        def fake_run(argv,*a,**k):
            r=R(); r.stdout="lab-control-01" if argv[0]=="hostname" else "inactive"; return r
        with mock.patch.object(hr.os,"geteuid",return_value=0), mock.patch.object(hr,"USERS_BASE",str(d/"users")), mock.patch.object(hr.subprocess,"run",side_effect=fake_run):
            plan=hr.retire_execute(Args(evidence=str(ep),execute=True))
        self.assertTrue(plan["executed"]); self.assertFalse(target.exists())
        self.assertNotIn(hr.ADMIN32,exports.read_text()); self.assertIn("/data/keep",exports.read_text())

    def test_archive_unmount_failure_keeps_mountpoint(self):
        d=pathlib.Path(tempfile.mkdtemp()); src=d/"src"; src.mkdir(); (src/"x").write_text("x")
        mount=d/"mount"; mount.mkdir(); (mount/"platform-backup/legacy-control-r34").mkdir(parents=True)
        args=Args(source=str(src),target=str(mount/"platform-backup/legacy-control-r34"))
        class R: returncode=32; stdout=""; stderr="busy"
        with mock.patch.object(hr,"ARCHIVE_SOURCE",str(src)), mock.patch.object(hr.os,"geteuid",return_value=0),              mock.patch.object(hr,"_verify_data_mount"), mock.patch.object(hr,"_mount_nas",return_value=mount),              mock.patch.object(hr,"_unmount",return_value=R()), mock.patch.object(hr,"_still_mounted",return_value=True),              mock.patch.object(hr.tempfile,"mkdtemp",return_value=str(mount)):
            with self.assertRaises(SystemExit): hr.archive_execute(args)
        self.assertTrue(mount.exists())

    def test_retire_invalid_input_stops_no_service(self):
        d=pathlib.Path(tempfile.mkdtemp()); ep=d/"ev.json"; ep.write_text(json.dumps({"legacy_members_retired":True}))
        calls=[]
        with mock.patch.object(hr.subprocess,"run",side_effect=lambda *a,**k: calls.append(a)):
            with self.assertRaises(SystemExit): hr.retire_execute(Args(evidence=str(ep)))
        self.assertEqual(calls,[])

    def test_compute_retirement_is_route_only_on_known_hosts(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = pathlib.Path(directory) / "receipt.json"
            route = "lab-nas-legacy-route.service"
            candidate = dict.fromkeys(hr.EVIDENCE, True)
            candidate.update(role="compute", stop_units=[route])
            cases = [
                ("lab-control-01", {}, False),
                ("lab-t4-01", {"exports_fragment": "/etc/exports.d/lab-storage.exports"}, False),
                ("lab-t4-01", {"delete_whitelist": [f"{hr.USERS_BASE}/{hr.ADMIN32}/home"]}, False),
                ("lab-t4-02", {}, True),
            ]
            for host, extra, allowed in cases:
                with self.subTest(host=host, extra=extra):
                    receipt.write_text(json.dumps({**candidate, **extra}))

                    def command(argv, **kwargs):
                        stdout = host if argv == ["hostname"] else "inactive"
                        return subprocess.CompletedProcess(argv, 0, stdout=stdout)

                    with mock.patch.object(hr.os, "geteuid", return_value=0), \
                         mock.patch.object(hr.subprocess, "run", side_effect=command) as run, \
                         mock.patch.object(hr.shutil, "rmtree") as delete:
                        if allowed:
                            plan = hr.retire_execute(Args(evidence=str(receipt)))
                            self.assertEqual(plan["actions"], [{"action": "stop", "unit": route}])
                        else:
                            with self.assertRaises(SystemExit):
                                hr.retire_execute(Args(evidence=str(receipt)))
                        delete.assert_not_called()
                        expected_calls = [["hostname"]]
                        if allowed:
                            expected_calls += [["systemctl", "stop", route], ["systemctl", "is-active", route]]
                        self.assertEqual([call.args[0] for call in run.call_args_list], expected_calls)

    def test_retire_gate_missing_forbidden_whitelist(self):
        d=pathlib.Path(tempfile.mkdtemp()); ev=d/"ev.json"
        ev.write_text(json.dumps({"legacy_members_retired":True}))
        plan=hr.retire_plan(Args(evidence=str(ev)))
        self.assertFalse(plan["allowed"]); self.assertTrue(plan["missing"])
        full={k:True for k in hr.EVIDENCE}; full["delete_whitelist"]=[hr.ADMIN]
        ev.write_text(json.dumps(full)); plan=hr.retire_plan(Args(evidence=str(ev)))
        self.assertFalse(plan["allowed"])
        full["delete_whitelist"]=["/data/lab-storage-platform/users/"+hr.ADMIN32+"/home"]
        full["stop_units"]=["lab-storage-internal-tunnel.service"]
        ev.write_text(json.dumps(full)); plan=hr.retire_plan(Args(evidence=str(ev)))
        self.assertFalse(plan["allowed"]); self.assertIn("forbidden",plan["reason"])
        full["stop_units"]=["lab-nas-legacy-address.service"]
        ev.write_text(json.dumps(full)); plan=hr.retire_plan(Args(evidence=str(ev)))
        self.assertTrue(plan["allowed"])


    def test_mount_rejects_wrong_export_even_same_server(self):
        d=pathlib.Path(tempfile.mkdtemp()); calls=[]
        class R: returncode=0; stdout=""; stderr=""
        def fake(argv, **kw):
            calls.append(argv)
            r=R()
            if argv[0]=="findmnt": r.stdout=hr.NAS_SERVER+":/nas/other\n"
            return r
        with mock.patch.object(hr,"_run",side_effect=fake):
            with self.assertRaises(SystemExit): hr._mount_nas(d)
        self.assertTrue(any(call[0]=="umount" for call in calls))

if __name__=="__main__": unittest.main()

import importlib.util, json, pathlib, subprocess, sys, tempfile, unittest
from unittest.mock import patch
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("provision",HERE/"provision.py"); prov=importlib.util.module_from_spec(spec); spec.loader.exec_module(prov)

def make_occ(root, inventory, group):
    script=root/"occ.py"
    data=root/"inventory.json"; data.write_text(json.dumps(inventory))
    members=root/"members.json"; members.write_text(json.dumps(group))
    script.write_text("""import json,sys,pathlib
root=pathlib.Path(__file__).parent
args=sys.argv[1:]
if args[0]=='files_external:list': print((root/'inventory.json').read_text())
elif args[0]=='group:list': print((root/'members.json').read_text())
""")
    return [sys.executable,str(script)]

class Tests(unittest.TestCase):
    def config(self, root, inventory, group):
        return {"data_root":str(root/"data"),"nas_mount":str(root/"nas"),
                "sources":{"datasets":str(root/"nas/datasets"),"models":str(root/"nas/models")},
                "occ":make_occ(root,inventory,group),
                "submit_members_command":[sys.executable,str(root/"occ.py"),"group:list"],
                "submit_group":"lab-students","state_file":str(root/"state.json")}
    def test_preview_plans_only_two_mounts_and_upload_dirs(self):
        root=pathlib.Path(tempfile.mkdtemp()); inventory=[]; group={"lab-students":["u1","u2"]}
        p=prov.Provision(self.config(root,inventory,group)); plan=p.plan()
        self.assertEqual({x["source"] for x in plan["mounts"]},{str(root/"nas/datasets"),str(root/"nas/models")})
        self.assertEqual(len(plan["mounts"]),2); self.assertEqual(plan["users"],["u1","u2"])
        self.assertTrue(plan["preview"]); self.assertEqual(len(plan["upload_dirs"]),6)
        self.assertIn(str(root/"data/u1/files/Library Uploads"),plan["upload_dirs"])
    def test_refuses_nas_root_or_wrong_source(self):
        root=pathlib.Path(tempfile.mkdtemp()); c=self.config(root,[],{"lab-students":["u1"]})
        c["sources"]["datasets"]=str(root/"nas"); c["sources"]["models"]=str(root/"nas/models")
        with self.assertRaises(ValueError): prov.Provision(c)
    def test_existing_mount_source_mismatch_refused(self):
        root=pathlib.Path(tempfile.mkdtemp()); inventory=[{"mount_point":"/datasets","mount_id":1,"configuration":{"datadir":"/wrong"}}]
        with self.assertRaises(ValueError): prov.Provision(self.config(root,inventory,{"lab-students":["u1"]})).plan()

    def fake_run(self, mounts, group, fail_readonly=None):
        scans=[]; groups={"lab-students":list(group)}
        def run(args):
            if args[0]=="members":
                return subprocess.CompletedProcess(args,0,json.dumps({"lab-students":group}),"")
            if "group:list" in args:
                return subprocess.CompletedProcess(args,0,json.dumps(groups),"")
            if "group:add" in args:
                groups[args[2]]=[]; return subprocess.CompletedProcess(args,0,'',"")
            if "group:delete" in args:
                groups.pop(args[2],None); return subprocess.CompletedProcess(args,0,'',"")
            if "files_external:list" in args:
                return subprocess.CompletedProcess(args,0,json.dumps(mounts),"")
            if "files_external:create" in args:
                name=args[2]; mid=max([m.get("mount_id",0) for m in mounts]+[0])+1
                temp = next((a.split("=",1)[1] for a in args if a.startswith("--applicable-group=")), None)
                mounts.append({"mount_id":mid,"mount_point":"/"+name,
                               "configuration":{"datadir":args[args.index("--config")+1].split("=",1)[1]},
                               "options":{"readonly":False,"enable_sharing":True,"filesystem_check_changes":0},
                               "applicable_groups":[temp] if temp else [],"applicable_users":[]})
                return subprocess.CompletedProcess(args,0,'',"")
            if "files_external:option" in args:
                mid=int(args[2]); option=args[3]; value=args[4]
                if fail_readonly and option=="readonly": return subprocess.CompletedProcess(args,1,"","simulated")
                mount=next(m for m in mounts if m["mount_id"]==mid)
                mount.setdefault("options",{})[option] = value.lower()=="true" if value.lower() in ("true","false") else int(value)
                return subprocess.CompletedProcess(args,0,'',"")
            if "files_external:applicable" in args:
                mid=int(args[-1]); mount=next(m for m in mounts if m["mount_id"]==mid)
                grp=args[-2]
                if "--add-group" in args and grp not in mount.setdefault("applicable_groups",[]):
                    mount["applicable_groups"].append(grp)
                if "--remove-group" in args:
                    mount["applicable_groups"]=[g for g in mount.get("applicable_groups",[]) if g != grp]
                return subprocess.CompletedProcess(args,0,'',"")
            if "files_external:delete" in args:
                mid=int(args[2]); mounts[:] = [m for m in mounts if m["mount_id"]!=mid]
                return subprocess.CompletedProcess(args,0,'',"")
            if "files:scan" in args:
                scans.append(args[2]); return subprocess.CompletedProcess(args,0,'',"")
            raise AssertionError(args)
        return run, scans

    def test_first_repeat_and_rollback(self):
        root=pathlib.Path(tempfile.mkdtemp()); (root/"nas").mkdir(); (root/"data/u1/files").mkdir(parents=True)
        c=self.config(root,[],{"lab-students":["u1"]}); c["occ"]=["occ"]; c["submit_members_command"]=["members"]
        c["data_root"]=str(root/"data"); p=prov.Provision(c); mounts=[]
        run,scans=self.fake_run(mounts,["u1"]); p.mounts=lambda: mounts
        with patch.object(prov,"run",run), patch.object(prov.os,"geteuid",return_value=0), patch.object(prov.os,"chown"):
            p.apply(); first=json.loads(p.state_path.read_text())
            p.apply(); second=json.loads(p.state_path.read_text())
            self.assertEqual(first["created_mounts"],second["created_mounts"])
            self.assertEqual(scans,["u1","u1"])
            (root/"data/u1/files/Library Uploads/datasets/keep.txt").write_text("keep")
            p.rollback(str(p.state_path)); self.assertEqual(mounts,[])
            self.assertTrue((root/"data/u1/files/Library Uploads/datasets/keep.txt").exists())
        self.assertEqual(len(first["created_mounts"]),2)

    def test_readonly_failure_and_retry_restore(self):
        root=pathlib.Path(tempfile.mkdtemp()); (root/"nas").mkdir(); (root/"data/u1/files").mkdir(parents=True)
        mounts=[{"mount_id":1,"mount_point":"/datasets","configuration":{"datadir":str(root/"nas/datasets")},
                 "options":{"readonly":False,"enable_sharing":True,"filesystem_check_changes":0},
                 "applicable_groups":["lab-students"],"applicable_users":[]},
                {"mount_id":2,"mount_point":"/models","configuration":{"datadir":str(root/"nas/models")},
                 "options":{"readonly":False,"enable_sharing":True,"filesystem_check_changes":0},
                 "applicable_groups":["lab-students"],"applicable_users":[]}]
        c=self.config(root,mounts,{"lab-students":["u1"]}); c["occ"]=["occ"]; c["submit_members_command"]=["members"]
        p=prov.Provision(c); p.mounts=lambda: mounts
        fail_run,_=self.fake_run(mounts,["u1"],fail_readonly=True)
        with patch.object(prov,"run",fail_run), patch.object(prov.os,"geteuid",return_value=0), patch.object(prov.os,"chown"):
            with self.assertRaises(RuntimeError): p.apply()
            self.assertFalse(mounts[0]["options"]["readonly"])
            self.assertIn("changed_options", json.loads(p.state_path.read_text()))
        good_run,_=self.fake_run(mounts,["u1"])
        with patch.object(prov,"run",good_run), patch.object(prov.os,"geteuid",return_value=0), patch.object(prov.os,"chown"):
            p.apply(); self.assertTrue(all(m["options"]["readonly"] for m in mounts))
            p.rollback(str(p.state_path)); self.assertFalse(any(m["options"]["readonly"] for m in mounts))

    def test_rollback_refuses_replaced_or_unrecorded_mounts(self):
        root=pathlib.Path(tempfile.mkdtemp()); (root/"nas").mkdir(); (root/"data/u1/files").mkdir(parents=True)
        c=self.config(root,[],{"lab-students":["u1"]}); c["occ"]=["occ"]; c["submit_members_command"]=["members"]
        c["data_root"]=str(root/"data"); p=prov.Provision(c); mounts=[]
        run,_=self.fake_run(mounts,["u1"]); p.mounts=lambda: mounts
        with patch.object(prov,"run",run), patch.object(prov.os,"geteuid",return_value=0), patch.object(prov.os,"chown"):
            p.apply()
            self.assertEqual(len(mounts),2)
            # Same-name replacement: rollback must not delete either mount.
            original={m["mount_point"]:m["mount_id"] for m in mounts}
            for m in mounts:
                if m["mount_point"]=="/datasets": m["mount_id"]=77
            with self.assertRaises(RuntimeError): p.rollback(str(p.state_path))
            self.assertEqual(len(mounts),2)
            for m in mounts:
                if m["mount_point"]=="/datasets": m["mount_id"]=original["/datasets"]
            # Source changed: stop before deleting.
            for m in mounts:
                if m["mount_point"]=="/datasets": m["configuration"]["datadir"]="/unexpected"
            with self.assertRaises(RuntimeError): p.rollback(str(p.state_path))
            self.assertEqual(len(mounts),2)
            for m in mounts:
                if m["mount_point"]=="/datasets": m["configuration"]["datadir"]=str(root/"nas/datasets")
            # Unrecorded ID: stop.
            state=json.loads(p.state_path.read_text()); state["created_mounts"][0]["mount_id"]=None; p.state_path.write_text(json.dumps(state))
            with self.assertRaises(RuntimeError): p.rollback(str(p.state_path))
            self.assertEqual(len(mounts),2)
            # Restore state and perform a successful double rollback.
            state["created_mounts"][0]["mount_id"]=original["/datasets"]; p.state_path.write_text(json.dumps(state))
            p.rollback(str(p.state_path)); p.rollback(str(p.state_path))
            self.assertEqual(mounts,[])

if __name__=="__main__": unittest.main()

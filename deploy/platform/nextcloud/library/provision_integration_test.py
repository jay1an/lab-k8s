#!/usr/bin/env python3
"""Isolated Nextcloud 34.0.6 actual OCC provision apply/rollback test (no sudo)."""
import importlib.util, json, pathlib, sys, tempfile
from unittest import mock
from integration_test import Case
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("provision",HERE/"provision.py"); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)

def find_option(mounts,name,key):
    for m in mounts:
        if (m.get("mount_point") or "").strip("/")==name:
            for container in ("options","configuration"):
                value=m.get(container)
                if isinstance(value,dict) and key in value: return value[key]
    return None

def opts(case):
    mounts=json.loads(case.occ("files_external:list","--output=json").stdout)
    return {name:{k:find_option(mounts,name,k) for k in ("readonly","enable_sharing","filesystem_check_changes")} for name in ("datasets","models")}

def main():
    case=Case("/home/jay1an/coder/development/target/review-r45.Q8MXYK2w")
    try:
        case.setup()
        # Establish observable pre-change options that provision must restore.
        for name in ("datasets","models"):
            mount=next(m for m in json.loads(case.occ("files_external:list","--output=json").stdout)
                       if (m.get("mount_point") or "").strip("/")==name)
            mid=mount["mount_id"]
            for option,value in (("readonly","false"),("enable_sharing","true"),("filesystem_check_changes","0")):
                case.occ("files_external:option",str(mid),option,value)
        before=opts(case)
        config={"data_root":str(case.instance/"data"),"nas_mount":str(case.nas),
                "sources":{"datasets":str(case.nas/"datasets"),"models":str(case.nas/"models")},
                "occ":[str(case.instance/"php"),str(case.instance/"nextcloud"/"occ")],
                "submit_members_command":[str(case.instance/"php"),str(case.instance/"nextcloud"/"occ"),"group:list","--output=json"],
                "submit_group":"lab-students","state_file":str(case.root/"provision-state.json")}
        provision=module.Provision(config)
        with mock.patch.object(module.os,"geteuid",return_value=0), mock.patch.object(module.os,"chown"):
            result=provision.apply()
        after=opts(case)
        # Public write remains refused while provision has made it read-only.
        (case.root/"new-data").write_text("new\n")
        write=case.dav("student1","Tmp-Student1-9x","PUT","/remote.php/dav/files/student1/datasets/existing.txt",data=case.root/"new-data")
        # Restore pre-change options and confirm.
        with mock.patch.object(module.os,"geteuid",return_value=0), mock.patch.object(module.os,"chown"):
            rolled=provision.rollback(str(case.root/"provision-state.json"))
        restored=opts(case)
        out={"before":before,"applied":result["applied"],"after":after,"public_write_after_apply":write,
             "rollback":rolled,"restored":restored,
             "apply_sets_readonly":all(after[n]["readonly"] is True for n in after),
             "rollback_restores":restored==before,
             "state_created": (case.root/"provision-state.json").is_file()}
        print(json.dumps(out,indent=1,sort_keys=True))
        if not (out["applied"] and out["apply_sets_readonly"] and write in (403,401) and out["rollback_restores"]):
            raise AssertionError("provision integration mismatch")
    finally:
        case.cleanup()

if __name__=="__main__": main()

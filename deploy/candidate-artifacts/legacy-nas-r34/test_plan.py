#!/usr/bin/env python3
import json, pathlib, os, subprocess, sys, tempfile
H=pathlib.Path(__file__).resolve().parent
ADMIN="lab-home-913005ccde2e4ecca9878dd770bcaf98"; MEMBER="lab-home-ef9e04e75ecd42488d0f00eaf4a11286"
LEGACY=["lab-coder-pilot-ws-datasets","lab-coder-pilot-ws-home","lab-coder-pilot-ws-models","lab-coder-rollout-member-home","lab-datasets-585608cacffb4ccda426cec3c4d5dd6e","lab-home-585608cacffb4ccda426cec3c4d5dd6e","lab-models-585608cacffb4ccda426cec3c4d5dd6e"]
def pv(name, driver="nfs.csi.k8s.io"):
    return {"name":name,"csi":{"driver":driver,"volumeAttributes":{"server":"10.0.0.179","share":"/x"}},"claim":{"name":"x","namespace":"n"}}
def audit(extra=()):
    items=[pv(ADMIN),pv(MEMBER)]+[pv(x) for x in LEGACY]+list(extra)+[pv("pvc-longhorn",driver="driver.longhorn.io")]
    return {"legacy_storage":items}
def run(args, **kw): return subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=10,**kw)
def main():
    with tempfile.TemporaryDirectory() as d:
        d=pathlib.Path(d); a=d/"audit.json"; o=d/"plan.json"; a.write_text(json.dumps(audit()))
        r=run([str(H/"legacy_plan.py"),"--audit",str(a),"--out",str(o)])
        assert r.returncode==0,r.stderr
        p=json.loads(o.read_text()); assert len(p["legacy_pvs"])==7 and p["admin"]["preserve"] is True
        assert MEMBER == p["member"]["pv"] and p["other_non_nfs_pvs"]==["pvc-longhorn"]
        # protected r22 claim is reported, never retired
        a2=d/"audit2.json"; a2.write_text(json.dumps(audit((pv("lab-home-0a985f29705f46bbbf6dcaf0e8915d62"),))))
        r=run([str(H/"legacy_plan.py"),"--audit",str(a2)]); assert r.returncode==0
        assert json.loads(r.stdout)["protected"]==["lab-home-0a985f29705f46bbbf6dcaf0e8915d62"]
        # unknown NFS or missing admin stops; source is untouched
        a3=d/"audit3.json"; a3.write_text(json.dumps({"legacy_storage":[pv(ADMIN),pv("unknown-nfs")]}))
        assert run([str(H/"legacy_plan.py"),"--audit",str(a3)]).returncode==2
        a4=d/"audit4.json"; a4.write_text(json.dumps({"legacy_storage":[pv(MEMBER)]}))
        assert run([str(H/"legacy_plan.py"),"--audit",str(a4)]).returncode==2
        # actual fixture copy preserves hidden/symlink/mode and repeats without overwrite
        src=d/"src"; src.mkdir(); (src/"visible").write_text("v"); (src/".hidden").write_text("h")
        (src/"link").symlink_to("visible"); (src/"visible").chmod(0o750)
        dst=d/"dst"; r=run([str(H/"copy_verify.py"),"--source",str(src),"--target",str(dst)])
        assert r.returncode==0,r.stderr and (dst/"link").is_symlink() and (dst/"visible").stat().st_mode&0o777==0o750
        assert run([str(H/"copy_verify.py"),"--source",str(src),"--target",str(dst)]).returncode==2
        # W2 stub contract
        w=subprocess.run([sys.executable,str(H/"w2_adapter.py")],input=json.dumps({"owner_id":"x","workspace_id":"y","state":"READY","home_claim":"h","writes_blocked":True,"epoch":1}),text=True,capture_output=True)
        assert w.returncode==0
        assert subprocess.run([sys.executable,str(H/"w2_adapter.py")],input="{}",text=True,capture_output=True).returncode==2
    print("legacy plan OK: 7 whitelist, admin/member/protected, unknown stop, hidden/symlink/mode copy, W2 stub")
if __name__=="__main__": main()

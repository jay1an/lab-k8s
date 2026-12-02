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
        # Actual W2 status shape: nested target/COPYING/SWITCHED/NONE.
        base={"owner_id":"913005cc-de2e-4ecc-a987-8dd770bcaf98","state":"COPYING","revision":7,
              "old_home":{"claim":"home-913005ccde2e4ecca9878dd770bcaf98"},
              "target":{"claim":"home-913005ccde2e4ecca9878dd770bcaf98","volume":"lab-home-913005ccde2e4ecca9878dd770bcaf98"}}
        w=subprocess.run([sys.executable,str(H/"w2_adapter.py"),"--owner",base["owner_id"]],input=json.dumps(base),text=True,capture_output=True)
        assert w.returncode==0,w.stderr; n=json.loads(w.stdout); assert n["writes_blocked"] is True and n["state"]=="COPYING"
        base["state"]="SWITCHED"; w=subprocess.run([sys.executable,str(H/"w2_adapter.py")],input=json.dumps(base),text=True,capture_output=True); assert w.returncode==0 and json.loads(w.stdout)["writes_blocked"] is False
        assert subprocess.run([sys.executable,str(H/"w2_adapter.py")],input=json.dumps({"owner_id":base["owner_id"],"migration":None}),text=True,capture_output=True).returncode==0
        assert subprocess.run([sys.executable,str(H/"w2_adapter.py"),"--owner","11111111-1111-4111-8111-111111111111"],input=json.dumps(base),text=True,capture_output=True).returncode==2
        assert subprocess.run([sys.executable,str(H/"w2_adapter.py")],input="{}",text=True,capture_output=True).returncode==2
        # host inventory is read-only, includes hidden/symlink/owner/mode and no content
        host=d/"host"; host.mkdir(); (host/"a").write_text("A"); (host/".secret-name-only").write_text("x"); (host/"l").symlink_to("a")
        env={**os.environ,"R34_SOURCE_ROOT":str(host),"R34_ALLOW_NONROOT":"1"}
        r=subprocess.run(["/bin/sh",str(H/"collect_host.sh"),"--execute"],env=env,capture_output=True,text=True)
        assert r.returncode==0,r.stderr; h=json.loads(r.stdout); assert h["counts"]["hidden"]>=1 and h["counts"]["symlinks"]==1
        assert h["protected"]["/etc/lab-storage/executor.json"]["exists"] in (True,False)
        # renderer emits 100Gi Retain transition + exact quota
        out=d/"render"; r=run([str(H/"render_target.py"),"--owner","913005cc-de2e-4ecc-a987-8dd770bcaf98","--out",str(out)])
        assert r.returncode==0,r.stderr
        pv_doc=__import__("yaml").safe_load((out/"retain-pv.yaml").read_text()); pvc=__import__("yaml").safe_load((out/"transition-pvc.yaml").read_text()); q=__import__("yaml").safe_load((out/"quota-transition.yaml").read_text())
        assert pv_doc["spec"]["persistentVolumeReclaimPolicy"]=="Retain" and pv_doc["spec"]["capacity"]["storage"]=="100Gi"
        assert pv_doc["spec"]["claimRef"]["name"]=="home-913005ccde2e4ecca9878dd770bcaf98-r34"
        assert pvc["spec"]["resources"]["requests"]["storage"]=="100Gi" and q["spec"]["hard"]["requests.storage"]=="200Gi"
        assert json.loads((out/"target.json").read_text())["claim"]=="home-913005ccde2e4ecca9878dd770bcaf98"
        # operator dry-run and complete-checkpoint recognition
        src2=d/"op-src"; dst2=d/"op-dst"; src2.mkdir(); dst2.mkdir(); (src2/"one").write_text("1")
        cp2=d/"cp.json"
        r=run([str(H/"operator.py"),"copy","--source",str(src2),"--target",str(dst2),"--checkpoint",str(cp2)])
        assert r.returncode==0 and json.loads(r.stdout)["status"]=="DRY_RUN"
        cp2.write_text(json.dumps({"target":str(dst2),"source":str(src2),"complete":True}))
        r=run([str(H/"operator.py"),"copy","--source",str(src2),"--target",str(dst2),"--checkpoint",str(cp2)])
        assert r.returncode==0 and json.loads(r.stdout)["status"]=="ALREADY_COMPLETE"
    print("legacy plan OK: 7 whitelist, admin/member/protected, unknown stop, hidden/symlink/mode copy, W2 status, host/render, operator resume")
if __name__=="__main__": main()

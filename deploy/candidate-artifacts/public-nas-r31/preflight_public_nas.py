#!/usr/bin/env python3
"""Read-only preflight for rendered public NAS PV/PVC candidates."""
import argparse, json, pathlib, sys
import yaml

def validate(docs, existing):
    pvs={d["metadata"]["name"]:d for d in docs if d.get("kind")=="PersistentVolume"}
    pvcs={(d["metadata"]["namespace"],d["metadata"]["name"]):d for d in docs if d.get("kind")=="PersistentVolumeClaim"}
    if len(pvs)!=4 or len(pvcs)!=4:
        raise ValueError("expected exactly four PVs and four PVCs")
    for name,pv in pvs.items():
        spec=pv["spec"]; ref=spec.get("claimRef") or {}; csi=spec.get("csi") or {}
        if ref.get("name") not in ("models","datasets") or not str(ref.get("namespace","")).startswith("coder-u-"):
            raise ValueError("PV must bind an exact owner namespace/models|datasets claim")
        if csi.get("driver")!="nfs.csi.k8s.io" or csi.get("readOnly") is not True:
            raise ValueError("PV must use read-only nfs.csi.k8s.io")
        if (csi.get("volumeAttributes") or {}).get("server")!="192.168.1.201" or \
           (csi.get("volumeAttributes") or {}).get("share") not in ("/nas/models","/nas/datasets"):
            raise ValueError("PV path/server outside the public candidate")
        if spec.get("persistentVolumeReclaimPolicy")!="Retain" or spec.get("accessModes")!=["ReadOnlyMany"]:
            raise ValueError("PV must be Retain/ReadOnlyMany")
        old=existing.get("pvs",{}).get(name)
        if old:
            oldref=old.get("spec",{}).get("claimRef") or {}
            if (oldref.get("namespace"),oldref.get("name")) != (ref.get("namespace"),ref.get("name")):
                raise ValueError("existing PV is bound to a different claim; refusing overwrite")
    for (ns,name),pvc in pvcs.items():
        spec=pvc["spec"]
        if spec.get("volumeName") not in pvs or spec.get("storageClassName")!="" or spec.get("accessModes")!=["ReadOnlyMany"]:
            raise ValueError("PVC must pin its matching static PV, class empty, ReadOnlyMany")
        old=existing.get("pvcs",{}).get(ns+"/"+name)
        if old and old.get("spec",{}).get("volumeName") not in (None,spec["volumeName"]):
            raise ValueError("existing PVC points at a different volume; refusing overwrite")
    return {"pvs":len(pvs),"pvcs":len(pvcs)}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--rendered",required=True); ap.add_argument("--existing",required=True); a=ap.parse_args()
    try:
        docs=[d for d in yaml.safe_load_all(pathlib.Path(a.rendered).read_text()) if d]
        existing=json.loads(pathlib.Path(a.existing).read_text())
        out=validate(docs,existing)
    except Exception as exc:
        print(json.dumps({"decision":"REFUSED","reason":str(exc)}),file=sys.stderr); return 2
    print(json.dumps({"decision":"READY",**out})); return 0
if __name__=="__main__": sys.exit(main())

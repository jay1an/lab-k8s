#!/usr/bin/env python3
"""Render the admin 100GiB Longhorn RWX transition/retain/quota handoff."""
import argparse, json, pathlib, re, sys
ADMIN = "913005cc-de2e-4ecc-a987-8dd770bcaf98"
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
SIZE = 107374182400

def render(owner, out):
    if not UUID.match(owner): raise ValueError("owner must be a canonical UUID")
    short = owner.replace("-", "")
    claim = "home-" + short
    transition = claim + "-r34"
    pv = "lab-home-" + short + "-r34"
    ns = "coder-u-" + owner
    target = {"claim": claim, "volume": pv, "storage_class": "lab-home-longhorn",
              "csi_driver": "driver.longhorn.io", "desired_bytes": SIZE}
    volume_name = pv
    volume_doc = {"apiVersion": "longhorn.io/v1beta2", "kind": "Volume",
                  "metadata": {"name": volume_name, "namespace": "longhorn-system"},
                  "spec": {"size": str(SIZE), "numberOfReplicas": 1,
                           "accessMode": "rwx", "dataLocality": "disabled",
                           "frontend": "blockdev", "fromBackup": ""}}
    pv_doc = {"apiVersion": "v1", "kind": "PersistentVolume",
              "metadata": {"name": pv, "labels": {"lab.example/r34-transition": "true"}},
              "spec": {"capacity": {"storage": "100Gi"}, "accessModes": ["ReadWriteMany"],
                       "persistentVolumeReclaimPolicy": "Retain", "storageClassName": "lab-home-longhorn",
                       "volumeMode": "Filesystem", "claimRef": {"namespace": ns, "name": transition},
                       "csi": {"driver": "driver.longhorn.io", "volumeHandle": volume_name, "fsType": "ext4",
                               "volumeAttributes": {"numberOfReplicas": "1", "share": "true",
                                                     "dataLocality": "disabled"}}}}
    pvc_doc = {"apiVersion": "v1", "kind": "PersistentVolumeClaim",
               "metadata": {"name": transition, "namespace": ns},
               "spec": {"accessModes": ["ReadWriteMany"], "storageClassName": "lab-home-longhorn",
                        "volumeName": pv, "resources": {"requests": {"storage": "100Gi"}}}}
    canonical_pv = {"apiVersion": "v1", "kind": "PersistentVolume",
                    "metadata": {"name": pv, "labels": {"lab.example/r34-canonical": "true"}},
                    "spec": {"capacity": {"storage": "100Gi"}, "accessModes": ["ReadWriteMany"],
                             "persistentVolumeReclaimPolicy": "Retain", "storageClassName": "lab-home-longhorn",
                             "volumeMode": "Filesystem", "claimRef": {"namespace": ns, "name": claim},
                             "csi": {"driver": "driver.longhorn.io", "volumeHandle": volume_name, "fsType": "ext4",
                                     "volumeAttributes": {"numberOfReplicas": "1", "share": "true", "dataLocality": "disabled"}}}}
    canonical_pvc = {"apiVersion": "v1", "kind": "PersistentVolumeClaim",
                     "metadata": {"name": claim, "namespace": ns},
                     "spec": {"accessModes": ["ReadWriteMany"], "storageClassName": "lab-home-longhorn",
                              "volumeName": pv, "resources": {"requests": {"storage": "100Gi"}}}}
    quota_final = {"apiVersion": "v1", "kind": "ResourceQuota",
                   "metadata": {"name": "lab-runtime-budget", "namespace": ns},
                   "spec": {"hard": {"persistentvolumeclaims": "1", "requests.storage": "100Gi"}}}
    quota = {"apiVersion": "v1", "kind": "ResourceQuota",
             "metadata": {"name": "lab-runtime-budget", "namespace": ns},
             "spec": {"hard": {"persistentvolumeclaims": "2", "requests.storage": "200Gi"}}}
    out = pathlib.Path(out); out.mkdir(parents=True, exist_ok=True)
    (out/"longhorn-volume.yaml").write_text(__import__("yaml").safe_dump(volume_doc, sort_keys=False))
    (out/"canonical-pv.yaml").write_text(__import__("yaml").safe_dump(canonical_pv, sort_keys=False))
    (out/"canonical-pvc.yaml").write_text(__import__("yaml").safe_dump(canonical_pvc, sort_keys=False))
    (out/"quota-final.yaml").write_text(__import__("yaml").safe_dump(quota_final, sort_keys=False))
    (out/"transition-pvc.yaml").write_text(__import__("yaml").safe_dump(pvc_doc, sort_keys=False))
    (out/"retain-pv.yaml").write_text(__import__("yaml").safe_dump(pv_doc, sort_keys=False))
    (out/"quota-transition.yaml").write_text(__import__("yaml").safe_dump(quota, sort_keys=False))
    (out/"target.json").write_text(json.dumps(target, indent=2)+"\n")
    return {"owner": owner, "namespace": ns, "claim": claim, "transition": transition, "pv": pv,
            "desired_bytes": SIZE, "volume": volume_name,
            "files": ["longhorn-volume.yaml", "transition-pvc.yaml", "retain-pv.yaml", "quota-transition.yaml", "canonical-pv.yaml", "canonical-pvc.yaml", "quota-final.yaml", "target.json"]}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--owner",required=True); ap.add_argument("--out",required=True); a=ap.parse_args()
    try: result=render(a.owner,a.out)
    except Exception as exc: print("REFUSED: "+str(exc),file=sys.stderr); return 2
    print(json.dumps(result)); return 0
if __name__=="__main__": sys.exit(main())

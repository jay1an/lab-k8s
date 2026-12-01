#!/usr/bin/env python3
"""Render read-only public models/datasets PV/PVC candidates for approved owners."""
import argparse, json, pathlib, re, sys
import yaml
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
DATASETS = {"models": "/nas/models", "datasets": "/nas/datasets"}
SERVER = "192.168.1.201"
DRIVER = "nfs.csi.k8s.io"

def render(owners):
    if not isinstance(owners, list) or not 1 <= len(owners) <= 2:
        raise ValueError("first R31 public NAS scope is one or two approved owners")
    if len({o.lower() for o in owners}) != len(owners) or any(not UUID.match(o) for o in owners):
        raise ValueError("owners must be distinct canonical UUIDs")
    docs = []
    for owner in owners:
        ns = "coder-u-" + owner
        for claim, share in DATASETS.items():
            pv = "lab-public-" + claim + "-" + owner.replace("-", "")
            docs += [
                {"apiVersion": "v1", "kind": "PersistentVolume",
                 "metadata": {"name": pv, "labels": {"lab.example/public-volume": claim}},
                 "spec": {"capacity": {"storage": "1Gi"}, "accessModes": ["ReadOnlyMany"],
                          "persistentVolumeReclaimPolicy": "Retain", "storageClassName": "",
                          "volumeMode": "Filesystem", "mountOptions": ["ro"],
                          "claimRef": {"apiVersion": "v1", "kind": "PersistentVolumeClaim",
                                       "namespace": ns, "name": claim},
                          "csi": {"driver": DRIVER, "volumeHandle": pv, "readOnly": True,
                                  "volumeAttributes": {"server": SERVER, "share": share}}}},
                {"apiVersion": "v1", "kind": "PersistentVolumeClaim",
                 "metadata": {"name": claim, "namespace": ns,
                              "labels": {"lab.example/public-volume": claim, "lab.example/owner-id": owner}},
                 "spec": {"accessModes": ["ReadOnlyMany"], "storageClassName": "",
                          "volumeName": pv, "volumeMode": "Filesystem",
                          "resources": {"requests": {"storage": "1Gi"}}}},
            ]
    return docs

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--owners", required=True, help="comma-separated approved owner UUIDs (A,B)")
    ap.add_argument("--out")
    a = ap.parse_args()
    try:
        owners = [x.strip() for x in a.owners.split(",") if x.strip()]
        docs = render(owners)
    except Exception as exc:
        print(json.dumps({"decision": "REFUSED", "reason": str(exc)}), file=sys.stderr)
        return 2
    text = yaml.safe_dump_all(docs, sort_keys=False)
    if a.out:
        pathlib.Path(a.out).write_text(text)
    print(text, end="")
    return 0

if __name__ == "__main__":
    sys.exit(main())

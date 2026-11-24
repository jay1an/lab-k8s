#!/usr/bin/env python3
import hashlib, json, pathlib, sys
ROOT=pathlib.Path(sys.argv[1]); bad=[]
for d in sorted(p for p in ROOT.iterdir() if p.is_dir()):
    idx=json.loads((d/"index.json").read_text()); m=idx["manifests"][0]; digest=m["digest"]
    raw=(d/"blobs/sha256"/digest.split(":",1)[1])
    if not raw.is_file(): bad.append((d.name,"manifest blob missing")); continue
    if "sha256:"+hashlib.sha256(raw.read_bytes()).hexdigest()!=digest: bad.append((d.name,"manifest digest mismatch")); continue
    doc=json.loads(raw.read_bytes()); entries=[(doc["config"]["digest"],doc["config"]["size"])]+[(l["digest"],l["size"]) for l in doc["layers"]]
    for dg,size in entries:
        p=d/"blobs/sha256"/dg.split(":",1)[1]
        if not p.is_file() or p.stat().st_size!=size: bad.append((d.name,"blob "+dg))
print(json.dumps({"images":len([p for p in ROOT.iterdir() if p.is_dir()]),"bad":bad},indent=1))
raise SystemExit(1 if bad else 0)

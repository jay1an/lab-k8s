#!/usr/bin/env python3
import argparse, hashlib, pathlib, tarfile
ROOT=pathlib.Path(__file__).resolve().parent
EXCLUDE={".terraform",".terraform.lock.hcl","__pycache__","dist"}
def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--out",default=str(ROOT/"dist"/"lab-gpu-t4.tar.gz")); a=ap.parse_args()
    out=pathlib.Path(a.out); out.parent.mkdir(parents=True,exist_ok=True)
    with tarfile.open(out,"w:gz") as tar:
        tar.add(ROOT, arcname=".", recursive=False)
        for p in sorted(ROOT.rglob("*")):
            rel=p.relative_to(ROOT)
            if any(x in EXCLUDE for x in rel.parts) or p.suffix in (".tfstate",".tfstate.backup"): continue
            if p.is_dir() or p.is_file():
                tar.add(p, arcname=str(rel), recursive=False)
    print(out); print("sha256:"+hashlib.sha256(out.read_bytes()).hexdigest())
if __name__=="__main__": main()

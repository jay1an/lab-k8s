#!/usr/bin/env python3
import hashlib, pathlib, tarfile
ROOT=pathlib.Path(__file__).resolve().parent; OUT=ROOT/"dist"; EXCLUDE={".terraform",".terraform.lock.hcl","__pycache__","dist"}
def main():
    OUT.mkdir(exist_ok=True)
    for name in ("lab-cpu-small","lab-gpu-standard","lab-gpu-premium"):
        out=OUT/(name+".tar.gz")
        with tarfile.open(out,"w:gz") as tar:
            for p in sorted(ROOT.rglob("*")):
                rel=p.relative_to(ROOT)
                if any(x in EXCLUDE for x in rel.parts) or p.suffix in (".tfstate",".tfstate.backup"): continue
                if p.is_file(): tar.add(p,arcname=str(rel))
        print(out, "sha256:"+hashlib.sha256(out.read_bytes()).hexdigest())
if __name__=="__main__": main()

#!/usr/bin/env python3
import hashlib, pathlib, shutil, tarfile, tempfile
ROOT=pathlib.Path(__file__).resolve().parent; OUT=ROOT/"dist"
PROFILES={"lab-cpu-small":"profiles/cpu-small-r38.tfvars",
          "lab-gpu-standard":"profiles/lab-gpu-standard-r38.tfvars",
          "lab-gpu-standard-future4":"profiles/lab-gpu-standard-future4.tfvars",
          "lab-gpu-premium":"profiles/lab-gpu-premium-r38.tfvars"}
EXCLUDE=(".terraform",".terraform.lock.hcl","__pycache__","dist")
def main():
    OUT.mkdir(exist_ok=True)
    for name, profile in PROFILES.items():
        with tempfile.TemporaryDirectory(prefix="r38-stage-") as d:
            stage=pathlib.Path(d)/"template"
            shutil.copytree(ROOT,stage,ignore=shutil.ignore_patterns(*EXCLUDE))
            shutil.copy2(ROOT/profile, stage/"pilot.tfvars")
            out=OUT/(name+".tar.gz")
            with tarfile.open(out,"w:gz") as tar:
                for p in sorted(stage.rglob("*")):
                    rel=p.relative_to(stage)
                    if p.is_file(): tar.add(p,arcname=str(rel))
            print(out, "profile="+profile, "sha256:"+hashlib.sha256(out.read_bytes()).hexdigest())
if __name__=="__main__": main()

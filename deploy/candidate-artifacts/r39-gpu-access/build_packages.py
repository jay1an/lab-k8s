#!/usr/bin/env python3
import hashlib, pathlib, shutil, tarfile, tempfile
ROOT=pathlib.Path(__file__).resolve().parent; OUT=ROOT/"dist"
PROFILES={"lab-cpu-small":"profiles/cpu-small-r38.tfvars",
          "lab-gpu-standard":"profiles/lab-gpu-standard-r38.tfvars",
          "lab-gpu-standard-r39":"profiles/lab-gpu-standard-r39.tfvars",
          "lab-gpu-t4-release":"profiles/lab-gpu-t4-release.tfvars",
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
                tar.add(stage, arcname=".", recursive=False)
                for p in sorted(stage.rglob("*")):
                    rel=p.relative_to(stage)
                    if any(x in EXCLUDE for x in rel.parts): continue
                    if p.is_dir() or p.is_file(): tar.add(p,arcname=str(rel),recursive=False)
            print(out, "profile="+profile, "sha256:"+hashlib.sha256(out.read_bytes()).hexdigest())
if __name__=="__main__": main()

#!/usr/bin/env python3
import copy, json, os, pathlib, subprocess, sys, tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]; S=ROOT/"apply_patches.py"
FIX=ROOT/"tests/fixtures/live-r44-baseline.json"
BASE=["11111111-1111-4111-8111-111111111111","22222222-2222-4222-8222-222222222222","33333333-3333-4333-8333-333333333333","44444444-4444-4444-8444-444444444444"]
NEW="55555555-5555-4555-8555-555555555555"
def main():
    with tempfile.TemporaryDirectory() as d:
        d=pathlib.Path(d); patches=d/"patches.json"; k=d/"kubectl"; log=d/"calls"
        args=[sys.executable,str(ROOT/"render_member_patches.py"),"--bundle",str(FIX),"--new-owner",NEW,"--out",str(patches)]
        for o in BASE: args += ["--existing-owner",o]
        subprocess.run(args,check=True,capture_output=True)
        fixture=json.loads(FIX.read_text())
        doc=json.loads(patches.read_text())
        k.write_text('''#!/bin/sh
if [ "$1" = get ]; then
  kind=$2; name=$3
  python3 - "$kind" "$name" <<'PYEOF'
import json,sys
d=json.load(open("'''+str(FIX)+'''"))["items"]
print(json.dumps(next(x for x in d if x["kind"]==sys.argv[1] and x["metadata"]["name"]==sys.argv[2])))
PYEOF
  exit 0
fi
if [ "$1" = patch ]; then echo "$*" >> "'''+str(log)+'''"; exit 0; fi
exit 3
'''); k.chmod(0o755)
        env={**os.environ,"PATH":str(d)+":"+os.environ["PATH"]}
        def run(*flags):
            if log.exists(): log.unlink()
            r=subprocess.run([sys.executable,str(S),"--file",str(patches),*flags],env=env,capture_output=True,text=True)

            assert r.returncode==0,r.stderr
            return log.read_text() if log.exists() else ""
        assert run()==""                         # default is read-only
        dry=run("--dry-run"); assert dry.count("\n")==4 and all("--dry-run=server" in line for line in dry.splitlines()),dry
        sync=run("--sync"); assert sync.count("\n")==4 and "patch" in sync and "--dry-run=server" not in sync
        # Rollback entry checks new -> old, not swapped twice.
        sys.path.insert(0,str(ROOT)); import apply_patches
        patched=copy.deepcopy(fixture["items"])
        e=doc["patches"][-1]  # Deployment
        dep=next(x for x in patched if x["kind"]=="Deployment")
        # Set both selectors/arg to new (only Deployment here).
        for op in e["patch"]:
            if op["op"]=="replace":
                parts=op["path"].strip("/").split("/"); cur=dep
                for p in parts[:-1]:
                    p=p.replace("~1","/").replace("~0","~"); cur=cur[int(p)] if isinstance(cur,list) else cur[p]
                cur[int(parts[-1]) if isinstance(cur,list) else parts[-1]]=op["value"]
        rb=next(x for x in doc["rollback"] if x["kind"]=="Deployment")
        assert apply_patches.plan(dep,rb)=="apply"
        # Restore old; rollback now sees target and skips.
        for op in rb["patch"]:
            if op["op"]=="replace":
                parts=op["path"].strip("/").split("/"); cur=dep
                for p in parts[:-1]:
                    p=p.replace("~1","/").replace("~0","~"); cur=cur[int(p)] if isinstance(cur,list) else cur[p]
                cur[int(parts[-1]) if isinstance(cur,list) else parts[-1]]=op["value"]
        assert apply_patches.plan(dep,rb)=="skip"
    print("apply modes OK: default read-only, dry-run server, sync writes; rollback not double-swapped")
if __name__=="__main__": main()

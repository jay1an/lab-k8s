#!/usr/bin/env python3
"""Run the R35 parameter checks against the real W2 params package in a temp copy."""
import argparse, pathlib, shutil, subprocess, sys, tempfile
GO="/home/jay1an/coder/tools/go/bin/go"
def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--w2",type=pathlib.Path,default=pathlib.Path("/home/jay1an/coder/development")); a=ap.parse_args()
    test=pathlib.Path(__file__).with_name("policy-params")/"r35_policy_test.go"
    with tempfile.TemporaryDirectory(prefix="r35-policy-params-") as d:
        root=pathlib.Path(d)/"lab-policy"
        shutil.copytree(a.w2/"services/lab-policy",root,ignore=shutil.ignore_patterns(".git","node_modules","coverage.out"))
        shutil.copy2(test,root/"internal/params/r35_policy_test.go")
        r=subprocess.run([GO,"test","./internal/params","-run","TestR35PilotBuildParameters","-count=1","-v"],
                         cwd=root,env={**__import__("os").environ,"GOTOOLCHAIN":"local","GOPROXY":"off"},capture_output=True,text=True,timeout=60)
        print(r.stdout+r.stderr,end="")
        return r.returncode
if __name__=="__main__": sys.exit(main())

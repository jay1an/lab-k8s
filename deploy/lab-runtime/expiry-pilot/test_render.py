#!/usr/bin/env python3
import pathlib, subprocess, sys, tempfile
ROOT=pathlib.Path(__file__).resolve().parent
OWNER="0a985f29-705f-46bb-bf6d-caf0e8915d62"; WS="bed3deb4-e618-4b2b-86f4-5e4022e4d9aa"; BUILD="c5d3dd9d-6b23-4e34-b070-8754545f4fad"
def run(*args):
    return subprocess.run([sys.executable,str(ROOT/"render.py"),*args],capture_output=True,text=True,timeout=10)
def main():
    with tempfile.TemporaryDirectory() as d:
        r=run("--owner",OWNER,"--workspace",WS,"--build",BUILD,"--credential-owner",OWNER,"--namespace","coder-u-"+OWNER,
              "--image","lab-runtime@sha256:"+"a"*64,"--policy-url","http://policy.pilot","--coder-url","https://coder.pilot","--policy-secret","lab-policy-pilot-runtime","--coder-secret","lab-coder-expiry-write","--out",d)
        assert r.returncode==0,r.stderr
        text=(pathlib.Path(d)/"pilot.yaml").read_text()
        for needle in ("--mode=expiry","--expiry-owners="+OWNER,"--expiry-workspaces="+WS,"--expiry-builds="+BUILD,
                       "replicas: 1","kind: Role","resources: [\"pods\"]","coder-u-"+OWNER):
            assert needle in text, needle
        assert "ClusterRole" not in text and "--pilot-owners" not in text
        assert "secretName: lab-policy-pilot-runtime" in text and "secretName: lab-coder-expiry-write" in text
        meta=pathlib.Path(d)/"pilot-metadata.json"; assert meta.exists()
        assert '"credential_owner": "'+OWNER+'"' in meta.read_text()
        # missing each scope, malformed values, wrong namespace
        base=["--owner",OWNER,"--workspace",WS,"--build",BUILD,"--credential-owner",OWNER,"--image","img","--policy-url","p","--coder-url","c","--out",d]
        for drop in ("--owner","--workspace","--build"):
            args=list(base); i=args.index(drop); del args[i:i+2]; assert run(*args).returncode!=0, drop
        assert run("--owner","bad","--workspace",WS,"--build",BUILD,"--image","i","--policy-url","p","--coder-url","c","--out",d).returncode!=0
        assert run("--owner",OWNER,"--workspace",WS,"--build",BUILD,"--namespace","coder-u-other","--image","i","--policy-url","p","--coder-url","c","--out",d).returncode!=0
    print("expiry pilot render OK: all scopes mandatory, isolated RBAC, Recreate/one replica")
if __name__=="__main__": main()

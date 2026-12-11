#!/usr/bin/env python3
import json, pathlib, subprocess, sys, tempfile
ROOT=pathlib.Path(__file__).resolve().parent; S=ROOT/"render_pair.py"
CPU_O="0a985f29-705f-46bb-bf6d-caf0e8915d62"; CPU_W="bed3deb4-e618-4b2b-86f4-5e4022e4d9aa"
GPU_O="ad3c6499-6743-4726-b209-836922715c87"; GPU_W="11111111-1111-4111-8111-111111111111"
def run(*a): return subprocess.run([sys.executable,str(S),*a],capture_output=True,text=True,timeout=10)
def main():
    r=run("--cpu-owner",CPU_O,"--cpu-workspace",CPU_W,"--gpu-owner",GPU_O,"--gpu-workspace",GPU_W)
    assert r.returncode==0,r.stderr
    d=json.loads(r.stdout); assert d["kind"]=="List" and len(d["items"])==2
    for item,owner,ws,label in zip(d["items"],(CPU_O,GPU_O),(CPU_W,GPU_W),("cpu","gpu")):
        assert item["metadata"]["namespace"]=="coder-u-"+owner
        sel=item["spec"]["podSelector"]["matchLabels"]
        assert sel["lab.example/owner-id"]==owner and sel["lab.example/workspace-id"]==ws
        assert sel["app"]=="coder-workspace" and sel["lab.example/managed-by"]=="lab-runtime"
        assert item["spec"]["egress"][0]["ports"]==[{"protocol":"TCP","port":443}]
        assert f"r43-{label}" in item["metadata"]["name"]
    # Invalid: same target, missing, old/other values all fail safely.
    assert run("--cpu-owner",CPU_O,"--cpu-workspace",CPU_W,"--gpu-owner",CPU_O,"--gpu-workspace",CPU_W).returncode!=0
    assert run("--cpu-owner","bad","--cpu-workspace",CPU_W,"--gpu-owner",GPU_O,"--gpu-workspace",GPU_W).returncode!=0
    assert run("--cpu-owner",CPU_O,"--gpu-owner",GPU_O,"--gpu-workspace",GPU_W).returncode!=0
    print("R43 pair egress OK: two exact managed-workload policies, HTTPS 443, no shared selector")
if __name__=="__main__": main()

#!/usr/bin/env python3
import json, pathlib, subprocess, sys, tempfile
from ipaddress import IPv4Address, IPv4Network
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
        assert item["metadata"]["name"] == f"lab-egress-r43-{label}-{ws}"
        rule = item["spec"]["egress"][0]["to"][0]["ipBlock"]
        excluded = [IPv4Network(cidr) for cidr in rule["except"]]
        for address in ("169.254.169.254", "192.168.1.201", "192.168.1.205", "172.21.15.176", "100.64.0.1", "10.96.0.1"):
            assert any(IPv4Address(address) in net for net in excluded), address
        assert not any(IPv4Address("1.1.1.1") in net for net in excluded)
    # Invalid: same target, missing, old/other values all fail safely.
    assert run("--cpu-owner",CPU_O,"--cpu-workspace",CPU_W,"--gpu-owner",CPU_O,"--gpu-workspace",CPU_W).returncode!=0
    assert run("--cpu-owner","bad","--cpu-workspace",CPU_W,"--gpu-owner",GPU_O,"--gpu-workspace",GPU_W).returncode!=0
    assert run("--cpu-owner",CPU_O,"--gpu-owner",GPU_O,"--gpu-workspace",GPU_W).returncode!=0
    args = ("--cpu-owner", CPU_O, "--cpu-workspace", CPU_W, "--gpu-owner", GPU_O, "--gpu-workspace", GPU_W)
    assert run(*args[:-1], CPU_W).returncode != 0
    assert run(*args, "--exclude-cidr", "0.0.0.0/0").returncode != 0
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder) / "candidate.json"
        assert run(*args, "--write", str(path)).returncode == 0
        original = path.read_bytes()
        assert run(*args, "--write", str(path)).returncode != 0
        assert path.read_bytes() == original
    print("R43 pair egress OK: two exact managed-workload policies, HTTPS 443, no shared selector")
if __name__=="__main__": main()

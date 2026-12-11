#!/usr/bin/env python3
import pathlib, subprocess, sys
ROOT=pathlib.Path(__file__).resolve().parents[1]; S=ROOT/"release/validate_release.py"
def run(*a): return subprocess.run([sys.executable,str(S),*a],capture_output=True,text=True,timeout=10)
def main():
    example=str(ROOT/"release/template-versions.example.json")
    assert run("--template","lab-cpu-small","--version","11111111-1111-4111-8111-111111111111","--host","coder.lab.apple1ab.site","--map",example).returncode!=0
    assert run("--template","lab-cpu-small","--version","11111111-1111-4111-8111-111111111111","--host","coder.lab.apple1ab.site","--map",example,"--allow-test").returncode==0
    assert run("--template","lab-gpu-t4","--version","22222222-2222-4222-8222-222222222222","--host","coder.lab.apple1ab.site","--map",example,"--allow-test").returncode==0
    assert run("--template","lab-cpu-small","--version","33333333-3333-4333-8333-333333333333","--host","coder.lab.apple1ab.site").returncode!=0
    assert run("--template","lab-cpu-small","--version","11111111-1111-4111-8111-111111111111","--host","coder-candidate.lab.internal").returncode!=0
    assert run("--template","unknown","--version","11111111-1111-4111-8111-111111111111","--host","coder.lab.apple1ab.site").returncode!=0
    print("release gate OK: wrong version/host/template rejected")
if __name__=="__main__": main()

#!/usr/bin/env python3
import pathlib, subprocess, sys
HERE=pathlib.Path(__file__).resolve().parent
def main():
    profile=HERE.parents[1]/"coder-pilot/workspace/profiles/gpu-t4-r33.tfvars"
    run=subprocess.run([sys.executable,str(HERE/"check_gpu_profile.py"),"--profile",str(profile)],capture_output=True,text=True)
    assert run.returncode==2 and "placeholder" in run.stderr.lower()
    run=subprocess.run([sys.executable,str(HERE/"check_gpu_profile.py"),"--profile",str(profile),"--allow-placeholder"],capture_output=True,text=True)
    assert run.returncode==0,run.stderr
    print("GPU profile test OK: placeholder refused; explicit allowance validates 1 T4 / 1vCPU / 2GiB")
if __name__=="__main__": main()

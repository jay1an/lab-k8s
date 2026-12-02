#!/usr/bin/env python3
import pathlib, subprocess, sys, tempfile
H=pathlib.Path(__file__).resolve().parent
A="0a985f29-705f-46bb-bf6d-caf0e8915d62"; IMG="lab.local/gpu-t4-pytorch@sha256:"+"a"*64
def main():
    with tempfile.TemporaryDirectory() as d:
        out=pathlib.Path(d)/"final.tfvars"
        r=subprocess.run([sys.executable,str(H/"render_gpu_profile.py"),"--owner",A,"--image",IMG,"--out",str(out)],capture_output=True,text=True)
        assert r.returncode==0,r.stderr
        text=out.read_text(); assert A in text and IMG in text and "0"*64 not in text
        r=subprocess.run([sys.executable,str(H/"render_gpu_profile.py"),"--owner","bad","--image",IMG,"--out",str(out)],capture_output=True,text=True)
        assert r.returncode==2
    print("GPU render test OK: owner-scoped claims, digest-pinned image, invalid owner refused")
if __name__=="__main__": main()

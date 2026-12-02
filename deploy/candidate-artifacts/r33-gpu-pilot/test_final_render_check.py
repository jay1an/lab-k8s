#!/usr/bin/env python3
import pathlib, subprocess, sys, tempfile
H=pathlib.Path(__file__).resolve().parent
A="0a985f29-705f-46bb-bf6d-caf0e8915d62"; B="11111111-1111-4111-8111-111111111111"; IMG="lab.local/synthetic-r33@sha256:"+"1"*64
def main():
    with tempfile.TemporaryDirectory() as d:
        for i, owner in enumerate((A,B)):
            out=pathlib.Path(d)/("any-output-%d"%i)/"final.tfvars"; out.parent.mkdir(parents=True)
            r=subprocess.run([sys.executable,str(H/"render_gpu_profile.py"),"--owner",owner,"--image",IMG,"--out",str(out)],capture_output=True,text=True)
            assert r.returncode==0,r.stderr
            c=subprocess.run([sys.executable,str(H/"check_gpu_profile.py"),"--profile",str(out)],capture_output=True,text=True)
            assert c.returncode==0,c.stderr
            assert owner in out.read_text()
        # extra claims / second owner must be rejected by the checker
        bad=pathlib.Path(d)/"bad.tfvars"
        bad.write_text((pathlib.Path(d)/"any-output-0/final.tfvars").read_text().replace('"models", "datasets"','"models", "datasets", "backup"'))
        c=subprocess.run([sys.executable,str(H/"check_gpu_profile.py"),"--profile",str(bad)],capture_output=True,text=True)
        assert c.returncode==2 and "models,datasets" in c.stderr
    print("final render->check OK: arbitrary output dirs, two owners, extra claim rejected")
if __name__=="__main__": main()

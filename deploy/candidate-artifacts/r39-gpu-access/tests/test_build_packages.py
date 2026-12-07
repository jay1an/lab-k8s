#!/usr/bin/env python3
import pathlib, shutil, subprocess, sys, tarfile
HERE=pathlib.Path(__file__).resolve().parents[1]
def main():
    dist=HERE/"dist"; shutil.rmtree(dist,ignore_errors=True)
    try:
        r=subprocess.run([sys.executable,str(HERE/"build_packages.py")],cwd=HERE,capture_output=True,text=True,timeout=30)
        assert r.returncode==0,r.stderr
        expected={
            "lab-cpu-small":(("gpu_model","\"none\""),("available_gpu_count","0")),
            "lab-gpu-standard":(("gpu_pool","\"gpu-standard\""),("approved_gpu_type_ids","\"tesla-t4-16gb\"")),
            "lab-gpu-standard-r39":(("available_gpu_count","2"),("gpu_model","\"Tesla-T4\"")),
            "lab-gpu-t4-release":(("available_gpu_count","2"),("pilot_owner_only","false")),
            "lab-gpu-premium":(("gpu_pool","\"gpu-premium\""),("template_enabled","false")),
        }
        for name, needles in expected.items():
            with tarfile.open(dist/(name+".tar.gz")) as tar:
                members=tar.getmembers()
                names=tar.getnames()
                assert any(m.name == "." and m.isdir() for m in members), (name,"missing root dir entry")
                for required_dir in ("scripts","tests","profiles","cluster"):
                    assert any(m.name.rstrip("/") == required_dir and m.isdir() for m in members), (name,required_dir,"missing directory entry")
                assert "pilot.tfvars" in names, (name,names)
                text=tar.extractfile("pilot.tfvars").read().decode()
                for key, needle in needles:
                    assert key in text and needle in text,(name,key,needle,text[:1000])
                assert not any(n=="dist" or n.startswith("dist/") for n in names)
        print("build_packages OK: each archive carries its effective profile and no dist")
    finally:
        shutil.rmtree(dist,ignore_errors=True)
if __name__=="__main__": main()

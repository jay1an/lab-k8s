#!/usr/bin/env python3
import pathlib, shutil, subprocess, sys, tarfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
def main():
    dist=ROOT/"dist"; shutil.rmtree(dist,ignore_errors=True)
    try:
        r=subprocess.run([sys.executable,str(ROOT/"build_packages.py")],cwd=ROOT,capture_output=True,text=True,timeout=30)
        assert r.returncode==0,r.stderr
        for name in ("lab-cpu-small","lab-gpu-t4"):
            with tarfile.open(dist/(name+".tar.gz")) as tar:
                members=tar.getmembers(); text=tar.extractfile("pilot.tfvars").read().decode()
                assert any(m.name=="." and m.isdir() for m in members)
                assert 'coder_access_host' in text and '"coder.lab.apple1ab.site"' in text
                assert 'coder_ca_config_map' in text and '= ""' in text
                if name == "lab-cpu-small":
                    assert "environment_jupyterlab" in text and '"cpu-dev-diagnostics-r26" = true' in text and '"cpu-vscode-web-v4-145-2" = false' in text
                if name == "lab-gpu-t4":
                    assert 'pool_label_key' in text and '"lab.example/pool"' in text
                assert "coder-candidate.lab.internal" not in text
                assert "lab-coder-ca" not in text
        print("R42 package OK: per-profile host/CA and unpackable directory entries")
    finally:
        shutil.rmtree(dist,ignore_errors=True)
if __name__=="__main__": main()

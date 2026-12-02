#!/usr/bin/env python3
import os, pathlib, subprocess, sys, tempfile, threading
HERE=pathlib.Path(__file__).resolve().parent
HELPER=HERE/"ensure_cli_path.py"
def run(home, bindir):
    return subprocess.run([sys.executable,str(HELPER),str(home),str(bindir)],text=True,capture_output=True)
def main():
    with tempfile.TemporaryDirectory() as td:
        home=pathlib.Path(td); bin=home/"bin"; bin.mkdir()
        profile=home/".bash_profile"; profile.write_text("# user config\nexport USER_SETTING=1\n")
        r=run(home,bin); assert r.returncode==0,r.stderr
        data=profile.read_text(); assert "# user config" in data and data.count("# >>> lab workspace tools >>>")==1
        # idempotent
        assert run(home,bin).returncode==0
        assert profile.read_text().count("# >>> lab workspace tools >>>")==1
        # login shell sees the tool; /etc/profile resets PATH first
        tool=bin/"workspace-status"; tool.write_text("#!/bin/sh\necho CLI-OK\n"); tool.chmod(0o755)
        out=subprocess.run(["/bin/bash","-lc","command -v workspace-status && workspace-status"],env={**os.environ,"HOME":str(home)},text=True,capture_output=True)
        assert out.returncode==0 and "CLI-OK" in out.stdout,(out.stdout,out.stderr)
        # custom PATH entry retained
        profile2=home/".profile"; profile2.write_text("export CUSTOM_PATH_MARK=1\n")
        (home/".bash_profile").unlink(); run(home,bin)
        out=subprocess.run(["/bin/bash","-lc","echo \"$CUSTOM_PATH_MARK\""],env={**os.environ,"HOME":str(home)},text=True,capture_output=True)
        assert "1" in out.stdout
    # Known image /etc/profile reset must not drop /opt/node/bin or
    # /opt/jupyterlab/bin; the user's custom entry must survive.
    with tempfile.TemporaryDirectory() as td:
        home=pathlib.Path(td); bindir=home/"bin"; bindir.mkdir()
        env={**os.environ,"HOME":str(home),"PATH":"/opt/node/bin:/opt/jupyterlab/bin:/usr/local/bin:/usr/bin:/bin"}
        assert run(home,bindir).returncode==0
        shell='PATH=/usr/local/bin:/usr/bin:/bin:/usr/local/games:/usr/games; export PATH; . "$HOME/.profile"; printf "%s" "$PATH"'
        out=subprocess.run(["/bin/bash","--noprofile","--norc","-c",shell],env=env,text=True,capture_output=True)
        paths=out.stdout.split(":")
        assert all(x in paths for x in (str(bindir),"/opt/node/bin","/opt/jupyterlab/bin")),paths

    # concurrent creation does not duplicate the managed block
    with tempfile.TemporaryDirectory() as td:
        home=pathlib.Path(td); bin=home/"bin"; bin.mkdir()
        ts=[threading.Thread(target=run,args=(home,bin)) for _ in range(2)]
        [t.start() for t in ts]; [t.join() for t in ts]
        data=(home/".profile").read_text(); assert data.count("# >>> lab workspace tools >>>")==1
    print("login PATH OK: preserves custom profile, idempotent/concurrent, bash -lc finds CLI")
if __name__=="__main__": main()

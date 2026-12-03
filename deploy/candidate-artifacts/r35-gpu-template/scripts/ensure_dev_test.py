#!/usr/bin/env python3
"""Exercise the actual workspace-startup ensure-dev.sh as a non-root user."""
import os
import pathlib
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE / "ensure-dev.sh"

def run(home, root_owner=False):
    env = dict(os.environ, LAB_HOME=str(home))
    if root_owner:
        bin_dir = pathlib.Path(tempfile.mkdtemp())
        dev = home / "dev"
        wrapper = bin_dir / "stat"
        wrapper.write_text("#!/bin/sh\nif [ \"$1\" = \"-c\" ] && [ \"$2\" = \"%u\" ] && [ \"$3\" = \"" + str(dev) + "\" ]; then echo 0; else exec /usr/bin/stat \"$@\"; fi\n")
        wrapper.chmod(0o755)
        env["PATH"] = str(bin_dir) + ":" + env.get("PATH", "")
    return subprocess.run(["sh", str(SCRIPT)], env=env, text=True, capture_output=True)

def main():
    if os.geteuid() == 0:
        raise SystemExit("run as non-root")
    with tempfile.TemporaryDirectory() as home:
        home = pathlib.Path(home)
        dev = home / "dev"
        dev.mkdir(mode=0o700)
        (dev / "keep").write_text("keep")
        r = run(home)
        assert r.returncode == 0, r.stderr
        assert (dev / "keep").read_text() == "keep"
    with tempfile.TemporaryDirectory() as home:
        home = pathlib.Path(home)
        (home / "dev").mkdir(mode=0o555)
        r = run(home)
        assert r.returncode != 0, "user-owned 0555 dev must not be renamed"
        assert not list(home.glob(".dev-before-r26-*"))
    with tempfile.TemporaryDirectory() as home:
        home = pathlib.Path(home)
        (home / "dev").mkdir(mode=0o555)
        r = run(home, root_owner=True)
        assert r.returncode == 0, r.stderr
        assert len(list(home.glob(".dev-before-r26-*"))) == 1
        assert (home / "dev").stat().st_mode & 0o777 == 0o700
    with tempfile.TemporaryDirectory() as home:
        home = pathlib.Path(home)
        (home / "dev").symlink_to(home / "target")
        assert run(home).returncode != 0
    print("workspace-startup ensure-dev OK: data preserved, user 0555 rejected, root legacy preserved/replaced, symlink rejected")

if __name__ == "__main__":
    main()

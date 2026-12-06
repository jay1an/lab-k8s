#!/usr/bin/env python3
import pathlib, shutil, subprocess, sys, tarfile, tempfile
HERE = pathlib.Path(__file__).resolve().parents[1]

def members(path):
    directories = {pathlib.PurePosixPath(".")}
    names = []
    with tarfile.open(path, "r:gz") as tar:
        for member in tar:
            entry = pathlib.PurePosixPath(member.name)
            assert entry.parent in directories, f"missing directory before {entry}"
            if member.isdir():
                directories.add(entry)
            names.append(member.name)
    return names

def main():
    with tempfile.TemporaryDirectory(prefix="r38-package-test-") as temp:
        fixture = pathlib.Path(temp) / "template"
        shutil.copytree(HERE, fixture, ignore=shutil.ignore_patterns(".terraform", "dist", "__pycache__"))
        dist = fixture / "dist"
        dist.mkdir()
        (dist / "old-archive-sentinel.tar.gz").write_bytes(b"old")
        for out in (dist / "first.tar.gz", dist / "second.tar.gz"):
            r = subprocess.run([sys.executable, str(fixture / "build_package.py"), "--out", str(out)],
                               cwd=fixture, capture_output=True, text=True, timeout=30)
            assert r.returncode == 0, r.stderr
            names = members(out)
            assert not any(n == "dist" or n.startswith("dist/") for n in names), names
            assert not any("old-archive-sentinel" in n for n in names), names
            for required in ("main.tf", "pilot.tfvars", "scripts/workspace-status.py",
                             "cluster/nvidia-workspace-runtimeclass.yaml", "tests/lab_gpu_tiers.tftest.hcl"):
                assert required in names, (out, required, names[:10])
        print("build package OK: dist excluded, two consecutive archives contain template/dependencies, no old archive")

if __name__ == "__main__":
    main()

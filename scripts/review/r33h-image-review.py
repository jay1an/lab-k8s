#!/usr/bin/env python3
"""Check cached image imports and OCI metadata; not an HTTP or GPU smoke."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tarfile
import uuid

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="lab.local/gpu-dev:r33h")
    parser.add_argument("--archive", type=Path, default=Path("/home/jay1an/coder/target-r33/gpu-dev-r33h.oci.tar"))
    args = parser.parse_args()
    out = ROOT / "target/review-r33h-image"
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    container = None
    checks = []
    probe = '''import sys,os,json,torch,jupyterlab,curses,pathlib
print(json.dumps({"uid":os.getuid(),"python":sys.executable,"torch":torch.__version__,
"jupyterlab":jupyterlab.__version__,"cuda":torch.version.cuda,"cuda_available":torch.cuda.is_available(),
"tini":pathlib.Path("/usr/bin/tini").exists(),"nss":pathlib.Path("/usr/local/lib/libnss_wrapper.so").exists(),
"smoke_files":[str(p) for p in pathlib.Path("/opt/lab-tools").rglob("*gpu*smoke*")]}))'''
    try:
        container = subprocess.run(["buildah", "from", "--pull=never", "--name", "r33h-review-" + uuid.uuid4().hex[:8], args.image],
                                   check=True, text=True, capture_output=True, timeout=30).stdout.strip()
        for uid in [31011, 31012]:
            result = subprocess.run(["buildah", "run", "--isolation", "chroot", "--network", "host",
                                     "--user", f"{uid}:{uid}", "--workingdir", "/tmp", container,
                                     "--", "python3", "-B", "-c", probe],
                                    text=True, capture_output=True, timeout=40)
            checks.append({"uid": uid, "exit": result.returncode,
                           "stdout": result.stdout.strip(), "stderr": result.stderr[-500:]})
        with tarfile.open(args.archive, "r:") as archive:
            descriptor = json.load(archive.extractfile("index.json"))["manifests"][0]
            manifest = json.load(archive.extractfile("blobs/sha256/" + descriptor["digest"].split(":")[1]))
            for layer in manifest["layers"]:
                if archive.getmember("blobs/sha256/" + layer["digest"].split(":")[1]).size != layer["size"]:
                    raise ValueError("OCI layer is incomplete")
            artifact = {"archive_bytes": args.archive.stat().st_size, "manifest": descriptor["digest"],
                        "config": manifest["config"]["digest"], "layers": len(manifest["layers"])}
    finally:
        if container:
            subprocess.run(["buildah", "rm", container], check=True, capture_output=True, timeout=20)
    report = {"diagnostic_only": True, "image_unchanged": True, "checks": checks,
              "artifact": artifact, "review_container_removed": True}
    descriptor = os.open(out / "review.json", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps(report))
    return int(any(check["exit"] != 0 for check in checks))


if __name__ == "__main__":
    raise SystemExit(main())

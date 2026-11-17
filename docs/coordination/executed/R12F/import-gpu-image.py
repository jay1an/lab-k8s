#!/usr/bin/env python3
"""Import only the R12F collector image on one of the two compute nodes."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import tarfile


DIGEST = "sha256:2a83ef4d36a86b194ffd8b98b3b14ce20ecad6c99d1ef87b8074532b2bb08f3a"
IMAGE = "localhost/lab-gpu-collector@" + DIGEST


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path(__file__).resolve().parent / "lab-gpu-collector-r12f.oci.tar")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    node = socket.gethostname().split(".")[0]
    if node not in {"lab-t4-01", "lab-t4-02"}:
        parser.error("run on lab-t4-01 or lab-t4-02, not the control node")
    with tarfile.open(args.archive) as archive:
        index = json.load(archive.extractfile("index.json"))
        if len(index["manifests"]) != 1 or index["manifests"][0]["digest"] != DIGEST:
            parser.error("archive does not name the expected collector image")
    command = ["ctr", "-n", "k8s.io", "images", "import", "--local", "--platform", "linux/amd64", "--digests", "--base-name", "localhost/lab-gpu-collector", str(args.archive.resolve())]
    if not args.execute:
        print(json.dumps({"node": node, "image": IMAGE, "command": command, "executed": False}))
        return
    if os.geteuid() != 0:
        parser.error("--execute requires sudo in your terminal")
    subprocess.run(command, check=True)
    names = subprocess.check_output(["ctr", "-n", "k8s.io", "images", "ls", "-q"], text=True).splitlines()
    if IMAGE not in names:
        raise SystemExit("import finished without the required image reference; do not deploy yet")
    print(json.dumps({"node": node, "image": IMAGE, "imported": True, "cluster_objects_changed": False}))


if __name__ == "__main__":
    main()

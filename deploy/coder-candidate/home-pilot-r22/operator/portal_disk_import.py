#!/usr/bin/env python3
"""Import only the prepared Policy and Portal images; default is a read-only check."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import socket
import subprocess
import tarfile

NAMES = {"lab-policy", "lab-portal"}


def inspect(bundle):
    if socket.gethostname().split(".")[0] != "lab-control-01" or platform.machine() != "x86_64":
        raise ValueError("this package is for lab-control-01 / amd64")
    rows = json.loads((bundle / "images.json").read_text())
    if len(rows) != 2 or {r["name"] for r in rows} != NAMES:
        raise ValueError("exactly the reviewed Policy and Portal images are required")
    for row in rows:
        path = Path(row["archive"])
        if path.is_symlink() or path.resolve() != bundle / "images" / (row["name"] + ".oci.tar"):
            raise ValueError("unexpected image archive path")
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", row["manifest_digest"]):
            raise ValueError("invalid OCI image reference")
        if row["image"] != "localhost/" + row["name"] + "@" + row["manifest_digest"]:
            raise ValueError("unexpected deployment image reference")
        with tarfile.open(path) as archive:
            index = json.load(archive.extractfile("index.json"))
            if len(index["manifests"]) != 1 or index["manifests"][0]["digest"] != row["manifest_digest"]:
                raise ValueError("archive manifest differs from the deployment reference")
            manifest = json.load(archive.extractfile("blobs/" + row["manifest_digest"].replace(":", "/")))
            cfg = json.load(archive.extractfile("blobs/" + manifest["config"]["digest"].replace(":", "/")))
            user = "101:101" if row["name"] == "lab-portal" else "65532:65532"
            if (cfg["os"], cfg["architecture"], cfg["config"].get("User")) != ("linux", "amd64", user):
                raise ValueError("unexpected image architecture or user")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        if args.execute and os.geteuid() != 0:
            raise ValueError("image import needs sudo in the operator terminal")
        bundle = args.bundle.resolve(strict=True)
        rows = inspect(bundle)
        if args.execute:
            prefix = ["ctr", "-n", "k8s.io", "images"]
            for row in rows:
                present = subprocess.check_output([*prefix, "list", "--quiet"], text=True).splitlines()
                if row["image"] not in present:
                    subprocess.run([*prefix, "import", "--local", "--platform", "linux/amd64", "--digests",
                                    "--base-name", "localhost/" + row["name"], row["archive"]], check=True)
                present = subprocess.check_output([*prefix, "list", "--quiet"], text=True).splitlines()
                if row["image"] not in present:
                    table = subprocess.check_output([*prefix, "list"], text=True)
                    sources = [p[0] for line in table.splitlines()
                               if len(p := line.split()) >= 3 and p[2] == row["manifest_digest"]]
                    if not sources:
                        raise ValueError("imported image reference is absent: " + row["name"])
                    subprocess.run([*prefix, "tag", sources[0], row["image"]], check=True)
            result = {"imported": True, "count": 2, "images": [r["image"] for r in rows],
                      "services_updated": False}
            marker = bundle / "checks/imported.json"
            marker.write_text(json.dumps(result, indent=2) + "\n")
            # Public image references only; the owning operator must read the
            # root-created marker even when sudo uses umask 077. Parent is 0700.
            marker.chmod(0o644)
            print(json.dumps({"imported": True, "count": 2, "services_updated": False}))
        else:
            print(json.dumps({"checked": True, "count": len(rows), "imported": False}))
        return 0
    except (ValueError, OSError, KeyError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        print("Service image import stopped: " + str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

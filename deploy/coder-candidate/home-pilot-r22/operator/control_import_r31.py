#!/usr/bin/env python3
"""Import only the prepared R31 Policy, Runtime and Portal images; no service/Pod changes."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import socket
import subprocess
import tarfile

ROLES = {
    "control": ({"lab-control-01"}, {"lab-policy": "65532:65532", "lab-runtime": "65532:65532", "lab-portal": "101:101"}),
}


def inspect(bundle, role):
    hosts, expected = ROLES[role]
    if socket.gethostname().split(".")[0] not in hosts or platform.machine() != "x86_64":
        raise ValueError("this bundle/role does not match this node")
    rows = json.loads((bundle / "images.json").read_text())
    if len(rows) != len(expected) or {r["name"] for r in rows} != set(expected):
        raise ValueError("unexpected image set")
    for row in rows:
        path = bundle / "images" / (row["name"] + ".oci.tar")
        if path.is_symlink() or not re.fullmatch(r"sha256:[a-f0-9]{64}", row["manifest_digest"]):
            raise ValueError("unexpected archive/reference")
        prefix = "localhost/" if role == "control" else "lab.local/"
        if row["image"] != prefix + row["name"] + "@" + row["manifest_digest"]:
            raise ValueError("image reference is outside the prepared scope")
        with tarfile.open(path) as archive:
            index = json.load(archive.extractfile("index.json"))
            if len(index["manifests"]) != 1 or index["manifests"][0]["digest"] != row["manifest_digest"]:
                raise ValueError("archive reference differs from the plan")
            manifest = json.load(archive.extractfile("blobs/" + row["manifest_digest"].replace(":", "/")))
            cfg = json.load(archive.extractfile("blobs/" + manifest["config"]["digest"].replace(":", "/")))
            if (cfg["os"], cfg["architecture"], cfg["config"].get("User")) != ("linux", "amd64", expected[row["name"]]):
                raise ValueError("unexpected image platform/user")
            if (row["source_ref"] != (bundle / "SOURCE_REF").read_text().strip()
                    or cfg["config"].get("Labels", {}).get("org.opencontainers.image.revision") != row["source_ref"]):
                raise ValueError("image source revision differs from this bundle")
        row["archive"] = str(path)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--role", choices=ROLES, required=True)
    p.add_argument("--execute", action="store_true")
    args = p.parse_args()
    bundle = args.bundle.resolve(strict=True)
    rows = inspect(bundle, args.role)
    if not args.execute:
        print(json.dumps({"checked": True, "count": len(rows), "imported": False}))
        return
    if os.geteuid() != 0:
        raise ValueError("run image import with sudo in the operator terminal")
    prefix = ["ctr", "-n", "k8s.io", "images"]
    for row in rows:
        present = subprocess.check_output([*prefix, "list", "--quiet"], text=True, timeout=30).splitlines()
        if row["image"] not in present:
            base = row["image"].split("@", 1)[0]
            subprocess.run([*prefix, "import", "--local", "--platform", "linux/amd64", "--digests",
                            "--base-name", base, row["archive"]], check=True, timeout=600)
        present = subprocess.check_output([*prefix, "list", "--quiet"], text=True, timeout=30).splitlines()
        if row["image"] not in present:
            raise ValueError("the exact imported reference is missing")
    result = {"imported": True, "count": len(rows), "role": args.role,
              "images": [r["image"] for r in rows], "services_updated": False}
    checks = bundle / "checks"
    checks.mkdir(exist_ok=True)
    marker = checks / "imported.json"
    marker.write_text(json.dumps(result, indent=2) + "\n")
    marker.chmod(0o644)
    print(json.dumps({k: result[k] for k in ("imported", "count", "role", "services_updated")}))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, tarfile.TarError, subprocess.SubprocessError) as exc:
        raise SystemExit("R31 image import stopped: " + str(exc))

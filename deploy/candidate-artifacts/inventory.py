#!/usr/bin/env python3
"""Read-only inventory of candidate inputs, with SHA-256 and architecture.

The tool never executes the artifacts and never writes outside ``--output``.
It records each file's size, hash (or ``not_hashed`` above the size cap),
ELF architecture, classification (official/custom/recovery) and version hint.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

MACHINES = {62: "amd64", 183: "arm64"}


def sha256(path, cap):
    if cap and path.stat().st_size > cap:
        return None
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def elf_arch(path):
    try:
        with open(path, "rb") as stream:
            header = stream.read(20)
    except OSError:
        return None
    if len(header) < 20 or header[:4] != b"\x7fELF":
        return None
    return MACHINES.get(int.from_bytes(header[18:20], "little"), "other")


def classify(relative, path):
    text = str(relative).lower()
    if "snapshot" in text or "/backup" in text or "lab.local" in text or "custom" in text:
        return "custom/recovery"
    if "/releases/" in text:
        return "custom/recovery"
    if path.suffix in (".tar", ".gz", ".tgz", ".oci") or "image" in text:
        return "official/or-build-input"
    return "official"


def version_hint(relative, name):
    for part in Path(relative).parts:
        if part.startswith("v") and any(ch.isdigit() for ch in part):
            return part
    if name.startswith("coder"):
        return "coder-2.38.7 (verify from artifact)"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", action="append", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--max-hash-bytes", type=int, default=512 << 20)
    args = parser.parse_args()
    output = Path(args.output)
    if output.exists():
        print("output exists; refusing to overwrite", file=sys.stderr)
        return 1
    output.parent.mkdir(parents=True, exist_ok=True)
    items = []
    for root in args.root:
        root_path = Path(root).resolve()
        if not root_path.is_dir():
            print("root is not a directory: " + str(root_path), file=sys.stderr)
            return 1
        for path in sorted(root_path.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(root_path)
            digest = sha256(path, args.max_hash_bytes)
            items.append({
                "root": str(root_path),
                "path": str(relative),
                "bytes": path.stat().st_size,
                "sha256": digest,
                "hashStatus": "hashed" if digest else "not_hashed_above_cap",
                "arch": elf_arch(path),
                "classification": classify(relative, path),
                "versionHint": version_hint(relative, path.name),
            })
    document = {"version": 1, "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "maxHashBytes": args.max_hash_bytes, "items": items}
    output.write_text(json.dumps(document, indent=1) + "\n")
    print(json.dumps({"items": len(items), "output": str(output),
                      "unhashed": sum(1 for item in items if not item["sha256"])}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

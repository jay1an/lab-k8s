#!/usr/bin/env python3
"""Versioned, read-only public cache on a worker data SSD.

The cache is populated only by an administrator from a reviewed source tree.
Each version is immutable, checksum-recorded and published with an atomic
rename; Pods mount it through a read-only local PV (see the README contract).
A version that is referenced or has open files is never retired.

Mutating modes require ``--execute``. Without it the tool prints a plan.

    python3 cache.py publish --source /data/lab-assets/models/qwen --root /data/lab-cache \
        --resource qwen-7b --revision rev-001                      # plan
    python3 cache.py publish ... --execute                          # joint acceptance
    python3 cache.py verify --root /data/lab-cache
    python3 cache.py retire --root /data/lab-cache --resource qwen-7b --revision rev-001 --execute
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import sys
import time

NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
MANAGER = "lab-cache-v1"


def digest(path):
    sha = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


def tree_manifest(source):
    """Deterministic manifest of a regular-file tree; symlinks and devices are refused."""
    source = Path(source)
    if not source.is_dir():
        raise ValueError("source must be an existing directory")
    files = []
    for entry in sorted(source.rglob("*")):
        relative = entry.relative_to(source).as_posix()
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise ValueError("refusing symlink in cache source: " + relative)
        if stat.S_ISDIR(info.st_mode):
            continue
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("refusing non-regular file in cache source: " + relative)
        files.append({"path": relative, "bytes": info.st_size, "sha256": digest(entry)})
    if not files:
        raise ValueError("cache source contains no files")
    total = sum(item["bytes"] for item in files)
    manifest = {"version": 1, "files": files, "bytes": total,
                "manifestSha256": hashlib.sha256(
                    json.dumps(files, sort_keys=True).encode()).hexdigest()}
    return manifest


def index_path(root):
    return Path(root) / "index.json"


def load_index(root):
    try:
        document = json.loads(index_path(root).read_text())
    except FileNotFoundError:
        return {"version": 1, "resources": {}}
    if document.get("version") != 1 or not isinstance(document.get("resources"), dict):
        raise ValueError("cache index has an unexpected shape")
    return document


def save_index(root, document):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    temporary = root / ("." + secrets.token_hex(8) + ".index")
    with open(temporary, "w") as stream:
        json.dump(document, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, index_path(root))


def version_path(root, resource, revision):
    return Path(root) / resource / revision


def publish(args):
    if not NAME.fullmatch(args.resource) or not NAME.fullmatch(args.revision):
        raise ValueError("resource and revision must be lowercase identifiers")
    manifest = tree_manifest(args.source)
    target = version_path(args.root, args.resource, args.revision)
    report = {"version": 1, "mode": "plan", "resource": args.resource, "revision": args.revision,
              "target": str(target), "files": len(manifest["files"]), "bytes": manifest["bytes"],
              "manifestSha256": manifest["manifestSha256"]}
    if not args.execute:
        report["note"] = "no cache directory or index change was made"
        return report
    if target.exists():
        raise ValueError("cache revision already exists; versions are immutable")
    staging = Path(args.root) / ".staging" / secrets.token_hex(8)
    staging.mkdir(parents=True, mode=0o700)
    try:
        for item in manifest["files"]:
            destination = staging / item["path"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path(args.source) / item["path"], destination)
            if digest(destination) != item["sha256"]:
                raise ValueError("copy verification failed for " + item["path"])
            os.chmod(destination, 0o444)
        with open(staging / "manifest.json", "w") as stream:
            json.dump(manifest, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(staging / "manifest.json", 0o444)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Rename first: some filesystems refuse to move a read-only directory.
        # The version becomes visible atomically; hardening follows immediately.
        os.rename(staging, target)
        for directory in [target, *[p for p in target.rglob("*") if p.is_dir()]]:
            os.chmod(directory, 0o555)
        os.sync()
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
    document = load_index(args.root)
    document["resources"].setdefault(args.resource, {"revisions": {}})["revisions"][args.revision] = {
        "manifestSha256": manifest["manifestSha256"], "bytes": manifest["bytes"],
        "files": len(manifest["files"]), "publishedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "references": [], "state": "PUBLISHED",
    }
    save_index(args.root, document)
    report.update({"mode": "execute", "published": True})
    return report


def verify(args):
    root = Path(args.root)
    document = load_index(root)
    results = []
    for resource, entry in sorted(document["resources"].items()):
        for revision, record in sorted(entry["revisions"].items()):
            if args.resource and (resource != args.resource or revision != args.revision):
                continue
            base = version_path(root, resource, revision)
            try:
                manifest = json.loads((base / "manifest.json").read_text())
            except (OSError, ValueError) as error:
                results.append({"resource": resource, "revision": revision, "ok": False,
                                "error": "manifest unreadable: %s" % type(error).__name__})
                continue
            problems = []
            for item in manifest["files"]:
                path = base / item["path"]
                if not path.is_file() or path.is_symlink():
                    problems.append("missing or not a regular file: " + item["path"])
                elif digest(path) != item["sha256"]:
                    problems.append("checksum mismatch: " + item["path"])
            if hashlib.sha256(json.dumps(manifest["files"], sort_keys=True).encode()).hexdigest() != manifest["manifestSha256"]:
                problems.append("manifest hash does not cover its file list")
            results.append({"resource": resource, "revision": revision, "ok": not problems,
                            "problems": problems, "files": len(manifest["files"])})
    return {"version": 1, "checked": len(results), "ok": all(r["ok"] for r in results), "revisions": results}


def in_use(path):
    """A version is in use if the index references it or any process holds a file open."""
    target = os.path.realpath(path)
    open_files = 0
    complete = True
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            descriptors = list((process / "fd").iterdir())
        except PermissionError:
            complete = False
            continue
        except OSError:
            continue
        for descriptor in descriptors:
            try:
                resolved = os.readlink(descriptor)
            except OSError:
                continue
            if resolved.startswith(target + "/"):
                open_files += 1
    return {"openFiles": open_files, "scanComplete": complete}


def retire(args):
    document = load_index(args.root)
    entry = document["resources"].get(args.resource, {}).get("revisions", {}).get(args.revision)
    if entry is None:
        raise ValueError("no such cache revision")
    base = version_path(args.root, args.resource, args.revision)
    state = in_use(base)
    report = {"version": 1, "mode": "plan", "resource": args.resource, "revision": args.revision,
              "references": entry.get("references", []), "openState": state}
    if entry.get("references") or state["openFiles"] or not state["scanComplete"]:
        report["mode"] = "refused"
        report["note"] = "revision is referenced by a mount or in use; retirement is refused"
        return report
    if not args.execute:
        report["note"] = "no directory or index change was made"
        return report
    trash = Path(args.root) / ".trash" / (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + args.revision)
    trash.parent.mkdir(mode=0o700, exist_ok=True)
    # Some filesystems refuse to move a read-only directory; restore owner write
    # only for the move, then the retired copy stays inside the private trash.
    for directory in [base, *[p for p in base.rglob("*") if p.is_dir()]]:
        os.chmod(directory, 0o700)
    os.rename(base, trash)
    entry["state"] = "RETIRED"
    entry["retiredAt"] = str(trash)
    save_index(args.root, document)
    report.update({"mode": "execute", "movedTo": str(trash)})
    return report


def reference(args):
    document = load_index(args.root)
    entry = document["resources"].get(args.resource, {}).get("revisions", {}).get(args.revision)
    if entry is None:
        raise ValueError("no such cache revision")
    reference = {"namespace": args.namespace, "claim": args.claim}
    references = entry.setdefault("references", [])
    if args.action == "add":
        if reference not in references:
            references.append(reference)
    else:
        references = [item for item in references if item != reference]
        entry["references"] = references
    if args.execute:
        save_index(args.root, document)
    return {"version": 1, "mode": "execute" if args.execute else "plan",
            "references": entry.get("references", [])}


def render(args):
    """Read-only local PV/PVC pair for one published revision."""
    document = load_index(args.root)
    entry = document["resources"].get(args.resource, {}).get("revisions", {}).get(args.revision)
    if entry is None or entry.get("state") != "PUBLISHED":
        raise ValueError("only published revisions can be rendered")
    path = version_path(args.root, args.resource, args.revision)
    name = "cache-" + args.resource + "-" + args.revision
    labels = {"app.kubernetes.io/managed-by": MANAGER, "lab.example/managed-by": "lab-storage",
              "lab.example/cache-revision": args.revision}
    capacity = str(entry["bytes"] + 1048576)
    pv = {
        "apiVersion": "v1", "kind": "PersistentVolume",
        "metadata": {"name": name, "labels": labels},
        "spec": {
            "capacity": {"storage": capacity},
            "accessModes": ["ReadOnlyMany"], "volumeMode": "Filesystem",
            "storageClassName": "", "persistentVolumeReclaimPolicy": "Retain",
            "mountOptions": ["ro"],
            "local": {"path": str(path)},
            "nodeAffinity": {"required": {"nodeSelectorTerms": [{"matchExpressions": [
                {"key": "kubernetes.io/hostname", "operator": "In", "values": [args.node]}]}]}},
        },
    }
    claim = {
        "apiVersion": "v1", "kind": "PersistentVolumeClaim",
        "metadata": {"name": name, "namespace": args.namespace, "labels": labels},
        "spec": {"accessModes": ["ReadOnlyMany"], "volumeMode": "Filesystem",
                 "storageClassName": "", "volumeName": name,
                 "resources": {"requests": {"storage": capacity}}},
    }
    return {"apiVersion": "v1", "kind": "List", "items": [pv, claim]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("publish", "verify", "retire", "reference", "render"))
    parser.add_argument("--root", required=True)
    parser.add_argument("--source")
    parser.add_argument("--resource")
    parser.add_argument("--revision")
    parser.add_argument("--namespace")
    parser.add_argument("--claim", default="cache")
    parser.add_argument("--node")
    parser.add_argument("--action", choices=("add", "remove"))
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "publish":
            if not args.source or not args.resource or not args.revision:
                parser.error("publish requires --source, --resource and --revision")
            result = publish(args)
        elif args.command == "verify":
            result = verify(args)
        elif args.command == "retire":
            if not args.resource or not args.revision:
                parser.error("retire requires --resource and --revision")
            result = retire(args)
        elif args.command == "reference":
            if not (args.resource and args.revision and args.namespace and args.action):
                parser.error("reference requires --resource, --revision, --namespace and --action")
            result = reference(args)
        else:
            if not (args.resource and args.revision and args.namespace and args.node):
                parser.error("render requires --resource, --revision, --namespace and --node")
            result = render(args)
    except (ValueError, OSError) as error:
        print(json.dumps({"version": 1, "error": str(error)}, indent=2))
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Scratch volumes on a worker data SSD, with a real filesystem hard limit.

Scratch is Pod-scoped: a directory on the node's data SSD, pinned by a static
local PV, enforced by ext4 project quota (or XFS project quota), and reclaimed
only when it is provably unused.

Every mutating mode requires ``--execute``; without it the tool prints the plan
and changes nothing. Directory preparation, quota writes and PV/PVC creation are
root/cluster operations that the worker does not run (see
docs/coordination/PRIVILEGED-OPERATIONS.md).

Example review run on a compute node (as the storage administrator):

    python3 scratch.py preflight --mount /data --device /dev/sdb1 --helper /opt/lab-storage/bin/quota-helper
    python3 scratch.py allocate --root /data/lab-scratch --workspace <uuid> \
        --size-mib 200 --uid 10000 --node lab-t4-01 --namespace u-<id32> \
        --helper /opt/lab-storage/bin/quota-helper          # plan only
    python3 scratch.py allocate ... --execute                # joint acceptance

The rendered PV/PVC are written to stdout; the coordinator applies them after
review. Never apply a scratch PV without the quota limit read-back below.
"""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import storage  # noqa: E402
from workspace_plan import dns_label  # noqa: E402

PROJECT_START = 500000
PROJECT_END = 549999
MANAGER = "lab-scratch-v1"
MOUNT_OPTIONS = {"ext4": "prjquota", "xfs": "pquota"}


def read_mounts(path="/proc/self/mountinfo"):
    fields = {}
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return fields
    for line in lines:
        parts = line.split()
        try:
            separator = parts.index("-")
            target = parts[4].replace("\\040", " ")
            source, fstype, options = parts[separator + 1], parts[separator + 2], parts[separator + 3]
        except (ValueError, IndexError):
            continue
        fields[target] = {"source": source, "fstype": fstype,
                          "options": set(options.split(",")),
                          "superOptions": set(parts[separator + 3].split(","))}
    return fields


def mount_for(path, mounts=None):
    """Deepest mount point that contains ``path``."""
    path = os.path.abspath(path)
    mounts = mounts if mounts is not None else read_mounts()
    matches = [target for target in mounts if path == target or path.startswith(target.rstrip("/") + "/")]
    if not matches:
        raise ValueError("no mount contains " + path)
    return max(matches, key=len), mounts[max(matches, key=len)]


def preflight(mountpoint, device, helper, mounts=None):
    report = {"version": 1, "readOnly": True, "mountpoint": mountpoint, "blockers": [],
              "checks": {"platform": sys.platform, "architecture": os.uname().machine}}
    blockers = report["blockers"]
    if sys.platform != "linux" or os.uname().machine != "x86_64":
        blockers.append("Linux amd64 required")
        return report
    mounts = mounts if mounts is not None else read_mounts()
    target, mount = mount_for(mountpoint, mounts)
    report["checks"]["mount"] = {"target": target, "source": mount["source"],
                                 "fstype": mount["fstype"],
                                 "options": sorted(mount["options"])}
    if target != os.path.abspath(mountpoint):
        blockers.append("mountpoint is below another mount")
    if mount["fstype"] not in MOUNT_OPTIONS:
        blockers.append("scratch requires ext4 or xfs project quotas")
    if MOUNT_OPTIONS.get(mount["fstype"], "prjquota") not in mount["options"] | mount["superOptions"]:
        blockers.append("filesystem was not mounted with project quota enabled")
    if mount["source"] != device:
        blockers.append("device does not back this mountpoint")
    if not os.path.isabs(device) or not os.path.exists(device):
        blockers.append("device path is not an existing absolute path")
    root_source = mounts.get("/", {}).get("source")
    report["checks"]["rootDevice"] = root_source
    if root_source == mount["source"]:
        blockers.append("scratch would live on the system disk")
    try:
        usage = os.statvfs(mountpoint)
        report["checks"]["availableBytes"] = usage.f_bavail * usage.f_frsize
        report["checks"]["blockBytes"] = usage.f_frsize
    except OSError:
        blockers.append("filesystem usage is unreadable")
    try:
        service = subprocess.run(["systemctl", "is-active", "--quiet", "kubelet"], capture_output=True)
        report["checks"]["kubeletActive"] = service.returncode == 0
    except OSError:
        report["checks"]["kubeletActive"] = None
    try:
        quota = storage.LinuxQuota(helper, device).state()
        report["checks"]["projectQuota"] = quota
        if quota != {"accounting": True, "enforcement": True}:
            blockers.append("project quota accounting/enforcement is not active")
    except (OSError, ValueError, subprocess.CalledProcessError):
        blockers.append("project quota state unavailable; run with the reviewed root helper")
    report["ready"] = not blockers
    return report


class Registry:
    """Private JSON registry for scratch allocations; never reuses a project ID."""

    def __init__(self, root):
        self.dir = Path(root) / ".control"
        self.path = self.dir / "scratch-registry.json"

    def load(self):
        try:
            raw = self.path.read_text()
        except FileNotFoundError:
            return {"version": 1, "allocations": {}}
        document = json.loads(raw)
        if document.get("version") != 1 or not isinstance(document.get("allocations"), dict):
            raise ValueError("scratch registry has an unexpected shape")
        return document

    def save(self, document):
        self.dir.mkdir(mode=0o700, exist_ok=True)
        temporary = self.dir / (".registry-" + secrets.token_hex(8))
        with open(temporary, "w") as stream:
            json.dump(document, stream, sort_keys=True, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, self.path)
        directory = os.open(self.dir, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def allocate_project(document, backend):
    used = {entry["project_id"] for entry in document["allocations"].values()}
    for candidate in range(PROJECT_START, PROJECT_END + 1):
        if candidate in used:
            continue
        if backend.quota(candidate) == dict.fromkeys(
                ("blocks", "softBlocks", "inodes", "softInodes", "bytesUsed", "inodesUsed"), 0):
            return candidate
    raise ValueError("no free scratch project ID in the reserved range")


def allocate_plan(args, document, backend):
    workspace = str(__import__("uuid").UUID(args.workspace))
    existing = document["allocations"].get(workspace)
    if existing is not None:
        if existing["size_mib"] != args.size_mib or existing["node"] != args.node:
            raise ValueError("scratch allocation already exists with different parameters")
        return existing, False
    project = allocate_project(document, backend)
    entry = {
        "workspace": workspace, "uid": args.uid, "project_id": project,
        "size_mib": args.size_mib, "inode_limit": args.inode_limit,
        "node": args.node, "namespace": args.namespace,
        "path": str(Path(args.root) / workspace),
        "state": "PLANNED", "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    return entry, True


def allocate(args, backend, tree):
    if not dns_label(args.namespace) or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", args.node):
        raise ValueError("namespace and node must be DNS labels")
    workspace = str(__import__("uuid").UUID(args.workspace))
    root = Path(args.root)
    document = Registry(root).load()
    entry, created = allocate_plan(args, document, backend)
    entry["path"] = str(root / workspace)
    manifests = scratch_manifests(entry)
    report = {"version": 1, "mode": "execute", "allocation": entry,
              "exclusive": created, "manifests": manifests}
    if not args.execute:
        report["mode"] = "plan"
        report["note"] = "no directory, quota or registry change was made"
        return report

    # Real preparation: private root, private directory, project quota read back,
    # and only then hand the directory to the workspace UID. A crash before the
    # limit is set leaves an empty root-owned directory, never an open one.
    root.mkdir(mode=0o711, exist_ok=True)
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        tree.trusted(root_fd)
    finally:
        os.close(root_fd)
    directory = root / workspace
    directory.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if backend.project(fd)["projectID"] == 0:
            if os.listdir(directory):
                raise ValueError("refusing to adopt an existing non-empty scratch directory")
            backend.assign(fd, entry["project_id"])
        if backend.project(fd) != {"projectID": entry["project_id"], "inherit": True}:
            raise ValueError("scratch project binding did not persist")
        backend.limit({"project_id": entry["project_id"], "quota_mib": entry["size_mib"],
                       "inode_limit": entry["inode_limit"]})
        quota = backend.quota(entry["project_id"])
        if quota["blocks"] != entry["size_mib"] * 1024 or quota["softBlocks"] != entry["size_mib"] * 1024:
            raise ValueError("scratch hard limit did not persist")
        owner = backend.owner(fd)
        if owner[0] != entry["uid"]:
            if os.listdir(directory):
                raise ValueError("refusing to publish a non-empty scratch directory")
            backend.publish(fd, entry["uid"])
        if backend.owner(fd) != (entry["uid"], entry["uid"], 0o700):
            raise ValueError("scratch ownership mismatch")
        entry["state"] = "READY"
        document["allocations"][workspace] = entry
        Registry(root).save(document)
    finally:
        os.close(fd)
    return report


def scratch_manifests(entry):
    workspace, node = entry["workspace"], entry["node"]
    name = "scratch-" + workspace
    pv = "lab-scratch-" + node + "-" + workspace
    labels = {"app.kubernetes.io/managed-by": MANAGER, "resources.lab.internal/workspace-id": workspace}
    volume = {
        "apiVersion": "v1", "kind": "PersistentVolume",
        "metadata": {"name": pv, "labels": labels},
        "spec": {
            "capacity": {"storage": "%dMi" % entry["size_mib"]},
            "accessModes": ["ReadWriteOnce"], "volumeMode": "Filesystem",
            "storageClassName": "", "persistentVolumeReclaimPolicy": "Delete",
            "claimRef": {"namespace": entry["namespace"], "name": name},
            "local": {"path": entry["path"]},
            "nodeAffinity": {"required": {"nodeSelectorTerms": [{"matchExpressions": [
                {"key": "kubernetes.io/hostname", "operator": "In", "values": [node]}]}]}},
        },
    }
    claim = {
        "apiVersion": "v1", "kind": "PersistentVolumeClaim",
        "metadata": {"name": name, "namespace": entry["namespace"], "labels": labels},
        "spec": {
            "accessModes": ["ReadWriteOnce"], "volumeMode": "Filesystem",
            "storageClassName": "", "volumeName": pv,
            "resources": {"requests": {"storage": "%dMi" % entry["size_mib"]}},
        },
    }
    return {"items": [volume, claim]}


def open_files(path):
    """Count open descriptors under ``path``; report whether the scan was complete."""
    target = os.path.realpath(path)
    hits = 0
    readable = True
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            descriptors = list((process / "fd").iterdir())
        except PermissionError:
            readable = False
            continue
        except OSError:
            continue
        for descriptor in descriptors:
            try:
                resolved = os.readlink(descriptor)
            except OSError:
                continue
            if resolved == target or resolved.startswith(target + "/"):
                hits += 1
    return {"openDescriptors": hits, "scanComplete": readable}


def reclaim(args):
    root = Path(args.root)
    workspace = str(__import__("uuid").UUID(args.workspace))
    registry = Registry(root)
    document = registry.load()
    entry = document["allocations"].get(workspace)
    if entry is None:
        raise ValueError("no scratch allocation for this workspace")
    if not args.execute:
        return {"version": 1, "mode": "plan", "allocation": entry,
                "note": "no directory or registry change was made"}
    state = open_files(entry["path"])
    if state["openDescriptors"] or not state["scanComplete"]:
        raise ValueError("scratch directory is in use or the open-file scan was incomplete; refuse to reclaim")
    trash = root / ".trash" / (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + workspace)
    trash.parent.mkdir(mode=0o700, exist_ok=True)
    os.rename(entry["path"], trash)
    entry["state"] = "RECLAIMED"
    entry["trashedAt"] = str(trash)
    registry.save(document)
    return {"version": 1, "mode": "execute", "movedTo": str(trash), "openFiles": state}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("preflight", "allocate", "reclaim", "status"))
    parser.add_argument("--root")
    parser.add_argument("--mount")
    parser.add_argument("--device")
    parser.add_argument("--helper", type=Path)
    parser.add_argument("--workspace")
    parser.add_argument("--size-mib", type=int)
    parser.add_argument("--uid", type=int)
    parser.add_argument("--inode-limit", type=int, default=1000000)
    parser.add_argument("--node")
    parser.add_argument("--namespace")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    if args.command == "preflight":
        for value in (args.mount, args.device, args.helper):
            if value is None:
                parser.error("preflight requires --mount, --device and --helper")
        report = preflight(args.mount, args.device, str(args.helper))
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["ready"] else 1
    if args.command == "status":
        if not args.root:
            parser.error("status requires --root")
        document = Registry(args.root).load()
        print(json.dumps({"version": 1, "allocations": document["allocations"]}, indent=2, sort_keys=True))
        return 0
    required = {"root": args.root, "workspace": args.workspace, "helper": args.helper}
    missing = [key for key, value in required.items() if value is None]
    if missing:
        parser.error("missing " + ", ".join(missing))
    backend = storage.LinuxQuota(args.helper, args.device or "")
    tree = storage.Tree(os.getuid())
    try:
        if args.command == "allocate":
            for key in ("size_mib", "uid", "node", "namespace"):
                if getattr(args, key) is None:
                    parser.error("allocate requires --%s" % key.replace("_", "-"))
            result = allocate(args, backend, tree)
        else:
            if not args.workspace:
                parser.error("reclaim requires --workspace")
            result = reclaim(args)
    except (ValueError, OSError) as error:
        print(json.dumps({"version": 1, "error": str(error)}, indent=2))
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

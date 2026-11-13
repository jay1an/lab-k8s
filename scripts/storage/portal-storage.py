"""Offline review/render, read-only preflight, or explicit Linux administrator directory preparation."""
import argparse
import grp
import hashlib
import json
import os
from pathlib import Path
import platform
import pwd
import shutil
import stat
import subprocess
import uuid

from storage import MANAGER, LinuxQuota, absolute, config, prepare, run, strict_json

OWNER_LABEL = "lab.example/owner-id"
from workspace_plan import workspace_objects, validate_names


def protected_helper(helper):
    absolute(str(helper))
    for path in [helper, *helper.parents]:
        st = path.lstat()
        if stat.S_ISLNK(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
            raise ValueError("helper executable/ancestor is not root protected")
    if not helper.is_file():
        raise ValueError("helper must be a regular file")


def host_preflight(mountpoint, helper=None, expected_uuid=None):
    """Check the local storage device without requiring tenants or NFS clients."""
    absolute(mountpoint)
    checks = {"platform": platform.system(), "architecture": platform.machine()}
    blockers = []
    report = {"version": 1, "readOnly": True, "checks": checks,
              "blockers": blockers, "hostQuotaReady": False}
    if checks["platform"] != "Linux":
        blockers.append("Linux required")
        return report
    try:
        checks["nfsServiceActive"] = subprocess.run(
            ["systemctl", "is-active", "--quiet", "nfs-server"], capture_output=True,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
        ).returncode == 0
    except OSError:
        checks["nfsServiceActive"] = None

    try:
        fs = json.loads(run(["findmnt", "-J", "-T", mountpoint,
                             "-o", "TARGET,SOURCE,FSTYPE,OPTIONS,UUID,FSROOT"]))["filesystems"][0]
        checks["filesystem"] = fs
        if (fs["target"] != mountpoint or fs["fstype"] != "ext4" or fs["fsroot"] != "/"
                or not isinstance(fs.get("options"), str)
                or not fs.get("uuid") or (expected_uuid is not None and fs["uuid"] != expected_uuid)
                or not Path(fs["source"]).is_block_device()):
            blockers.append("mount/type/device/UUID mismatch")
            return report
    except (OSError, KeyError, IndexError, TypeError, ValueError, subprocess.CalledProcessError):
        blockers.append("filesystem mount inspection failed")
        return report

    options = set(fs["options"].split(","))
    if "prjquota" not in options:
        blockers.append("prjquota mount option missing")
    if "rw" not in options:
        blockers.append("filesystem is not mounted read-write")
    try:
        checks["availableBytes"] = shutil.disk_usage(mountpoint).free
    except OSError:
        checks["availableBytes"] = None
    try:
        info = run(["tune2fs", "-l", fs["source"]]).decode()
        features = next(line.split(":", 1)[1].split() for line in info.splitlines() if line.startswith("Filesystem features:"))
        checks["features"] = features
        if not {"project", "quota"} <= set(features):
            blockers.append("ext4 project/quota features missing")
    except (OSError, ValueError, StopIteration, subprocess.CalledProcessError):
        blockers.append("ext4 features unreadable; administrator inspection required")

    if helper is None:
        blockers.append("compiled quota helper state not verified")
    else:
        try:
            protected_helper(helper)
            state = LinuxQuota(helper, fs["source"]).state()
            checks["projectQuota"] = state
            if not isinstance(state, dict) or any(state.get(k) is not True for k in ("accounting", "enforcement")):
                blockers.append("project quota accounting/enforcement not active")
        except (OSError, ValueError, subprocess.CalledProcessError):
            blockers.append("project quota state unavailable; check trusted helper and kernel support")
    report["hostQuotaReady"] = not blockers
    return report


def preflight(c, helper=None):
    report = host_preflight(c["mountpoint"], helper, expected_uuid=c["filesystem_uuid"])
    blockers = report["blockers"]
    if report["hostQuotaReady"] and Path(c["storage_root"]).exists():
        try:
            actual = json.loads(run(["findmnt", "-J", "-T", c["storage_root"],
                                     "-o", "TARGET"]))["filesystems"][0]
            if actual["target"] != c["mountpoint"]:
                blockers.append("storage root is on a different/nested mount")
        except (OSError, KeyError, IndexError, TypeError, ValueError, subprocess.CalledProcessError):
            blockers.append("storage root mount inspection failed")
    report["checks"]["csiRequirement"] = "nfs.csi.k8s.io fsGroupPolicy=None must be separately reviewed/verified before Pod integration"
    report["directoryPreparationReady"] = not blockers
    return report


def render(c, datasets_claim="datasets", models_claim="models"):
    entries, exports = [], []
    public_claims = {"datasets": datasets_claim, "models": models_claim}

    def volume(u, kind, share, capacity, ro):
        key = uuid.UUID(u["id"]).hex
        # ADR-002: full canonical UUID in the namespace, uuid32 in claim names.
        namespace = "coder-u-" + str(uuid.UUID(u["id"]))
        name = public_claims[kind] if ro else "home-" + key
        pvname = "lab-" + kind + "-" + key
        labels = {"app.kubernetes.io/managed-by": MANAGER, OWNER_LABEL: u["id"]}
        access = ["ReadOnlyMany" if ro else "ReadWriteMany"]
        pv = {"apiVersion": "v1", "kind": "PersistentVolume", "metadata": {"name": pvname, "labels": labels}, "spec": {
            "capacity": {"storage": str(capacity) + "Mi"}, "accessModes": access, "volumeMode": "Filesystem",
            "storageClassName": "", "persistentVolumeReclaimPolicy": "Retain", "claimRef": {"namespace": namespace, "name": name},
            "mountOptions": ["nfsvers=4.1", "hard", "sec=sys"] + (["ro"] if ro else []),
            "csi": {"driver": "nfs.csi.k8s.io", "volumeHandle": c["nfs_server"] + "#" + share + "#" + namespace + "-" + kind,
                "readOnly": ro, "volumeAttributes": {"server": c["nfs_server"], "share": share, "mountPermissions": "0"}}}}
        pvc = {"apiVersion": "v1", "kind": "PersistentVolumeClaim", "metadata": {"namespace": namespace, "name": name, "labels": labels},
            "spec": {"accessModes": access, "volumeMode": "Filesystem", "storageClassName": "", "volumeName": pvname,
                "resources": {"requests": {"storage": str(capacity) + "Mi"}}}}
        entries.extend([pv, pvc])
    def export(path, ro):
        options = ["ro" if ro else "rw", "sync", "root_squash", "subtree_check", "sec=sys"]
        if ro:
            options += ["all_squash", "anonuid=65534", "anongid=65534"]
        exports.append(path + " " + " ".join(n + "(" + ",".join(options) + ")" for n in c["allowed_networks"]))
    for u in c["users"]:
        share = c["storage_root"] + "/users/" + uuid.UUID(u["id"]).hex + "/home"
        volume(u, "home", share, u["quota_mib"], False)
        export(share, False)
        for kind in ("datasets", "models"):
            volume(u, kind, c["storage_root"] + "/public/" + kind, c["public_capacity_mib"], True)
    for kind in ("datasets", "models"):
        export(c["storage_root"] + "/public/" + kind, True)
    return {"volumes.json": {"apiVersion": "v1", "kind": "List", "items": entries},
        "lab-storage.exports": "# Generated review material; no parent/users-root export.\n" + "\n".join(exports) + "\n",
        "lab-storage-nfs.conf": "[nfsd]\ntcp=y\nudp=n\nvers3=n\nvers4=y\nvers4.0=n\nvers4.1=y\nvers4.2=y\n",
        "integration.json": {"version": 1, "csiFsGroupPolicyRequired": "None", "podFsGroup": "owner UID=GID for Secret/emptyDir; NFS must not be recursively chowned",
            "home": "/home/dev", "public": {"datasets": "/datasets", "models": "/models"},
            "namespaceCreation": "main integration must bind/create immutable owner namespaces before PVC apply",
            "readOnlyVolumeMountsRequired": list(public_claims.values()), "quotaProof": "actual NFS EDQUOT acceptance is mandatory", "noDeletionLifecycle": True}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("render", "workspace-plan", "host-preflight", "preflight", "prepare"))
    p.add_argument("--config", type=Path)
    p.add_argument("--mountpoint", help="Existing Linux data mount for the host-only preflight")
    p.add_argument("--helper", type=Path)
    p.add_argument("--output", type=Path)
    p.add_argument("--execute", action="store_true")
    p.add_argument("--accounts", type=Path, help="Trusted array of portal administration user records")
    p.add_argument("--portal-namespace")
    p.add_argument("--datasets-claim")
    p.add_argument("--models-claim")
    a = p.parse_args()
    workspace_args = (a.accounts, a.portal_namespace, a.datasets_claim, a.models_claim)
    if a.mode == "host-preflight":
        if not a.mountpoint or any((a.config, a.output, a.execute, *workspace_args)):
            p.error("host-preflight requires --mountpoint and accepts an optional --helper")
        print(json.dumps(host_preflight(a.mountpoint, a.helper), indent=2))
        return
    if a.mountpoint is not None or not a.config:
        p.error("this mode requires --config; --mountpoint is for host-preflight")
    config_bytes = a.config.read_bytes()
    c = config(strict_json(config_bytes))
    if a.mode == "workspace-plan":
        if not all(workspace_args):
            p.error("workspace-plan requires --accounts, --portal-namespace, --datasets-claim and --models-claim")
    elif any(value is not None for value in workspace_args):
        p.error("workspace options require workspace-plan")
    if a.mode in ("render", "workspace-plan"):
        if a.execute or not a.output or a.helper:
            p.error("rendering requires a new --output directory")
        metadata = {"version": 1, "managedBy": MANAGER, "deployment": "not performed",
            "configSha256": hashlib.sha256(config_bytes).hexdigest(),
            "rollback": "unpublish only reviewed exports/manifests; retain registry, quota, homes and PVs"}
        if a.mode == "workspace-plan":
            validate_names(c, a.portal_namespace, a.datasets_claim, a.models_claim)
            source = a.accounts.read_bytes()
            namespace, tenant = workspace_objects(c, strict_json(source), a.portal_namespace)
            files = render(c, a.datasets_claim, a.models_claim)
            files.update({"namespaces.json": namespace, "tenant-prerequisites.json": tenant})
            metadata.update({"accountsSha256": hashlib.sha256(source).hexdigest(),
                "applyOrder": ["namespaces.json", "tenant-prerequisites.json", "volumes.json"],
                "requiredTenantRoles": ["lab-workspace-controller", "lab-portal-observer-personal"],
                "rollback": "close new admission and stop workloads; preserve user namespaces, volumes, registry and homes"})
        else:
            files = render(c)
        a.output.mkdir(parents=True, mode=0o700, exist_ok=False)
        hashes = {}
        for name, value in files.items():
            data = (json.dumps(value, indent=2) + "\n").encode() if isinstance(value, dict) else value.encode()
            (a.output / name).write_bytes(data); hashes[name] = hashlib.sha256(data).hexdigest()
        metadata["files"] = hashes
        (a.output / "plan.json").write_text(json.dumps(metadata, indent=2) + "\n")
        print("Review bundle rendered; no server or cluster changes.")
        return
    report = preflight(c, a.helper)
    if a.mode == "preflight" or not a.execute:
        print(json.dumps(report, indent=2))
        return
    if a.output or not a.helper or os.geteuid() != 0 or platform.machine() != "x86_64":
        raise ValueError("prepare requires Linux amd64 root, --helper, and no --output")
    if not report["directoryPreparationReady"]:
        raise ValueError("preflight blocked; no storage writes permitted")
    for u in c["users"]:
        for lookup in (pwd.getpwuid, grp.getgrgid):
            try:
                lookup(u["uid"])
            except KeyError:
                continue
            raise ValueError("POSIX ID collides with an existing server account/group")
    fs = report["checks"]["filesystem"]
    prepare(c, LinuxQuota(a.helper, fs["source"]))
    print("Persistent bindings, project flags, hard limits and home owners verified. NFS/cluster deployment and write acceptance remain separate.")


if __name__ == "__main__":
    main()

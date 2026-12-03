#!/usr/bin/env python3
"""R34M legacy-host observe/archive/retire preparation. Default: plan only."""
import argparse, json, os, pathlib, shutil, stat, subprocess, sys, tempfile

ADMIN = "913005cc-de2e-4ecc-a987-8dd770bcaf98"
ADMIN32 = ADMIN.replace("-", "")
MEMBER32 = "ef9e04e75ecd42488d0f00eaf4a11286"
USERS_BASE = "/data/lab-storage-platform/users"
ARCHIVE_SOURCE = "/data/lab-longhorn-backup"
ARCHIVE_SUFFIX = "/platform-backup/legacy-control-r34"
NAS_SERVER = "192.168.1.201"
NAS_EXPORT = "/nas"
DATA_UUID = "885c6f80-ad07-4926-a066-46a997e380d8"
DATA_MOUNT = "/data"
NAMESPACE = "coder-u-" + ADMIN
CLAIM = "home-" + ADMIN.replace("-", "")
PV = "lab-home-913005ccde2e4ecca9878dd770bcaf98-r34"
CONTROL_UNITS = ["lab-nas-legacy-address.service", "lab-storage-executor.service",
                 "lab-storage-runner.service", "lab-storage-observer-nfs.service"]
COMPUTE_UNITS = ["lab-nas-legacy-route.service"]
FORBIDDEN = ["lab-storage-internal-tunnel.service", "lab-storage-observer-longhorn.service",
             "lab-storage-observer.service"]
EVIDENCE = ["legacy_members_retired", "reservations_released", "no_legacy_nfs_pvc_pv",
            "no_legacy_consumers", "no_default_backup_dependency", "admin_ready_longhorn",
            "nas_backup_verified", "archive_readback_verified"]


def load(path):
    return json.loads(pathlib.Path(path).read_text())


def atomic_json(path, document, mode=None, owner=None):
    path = pathlib.Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise SystemExit("refusing symlink registry")
    st = path.stat() if path.exists() else None
    tmp = path.with_name(path.name + ".tmp." + str(os.getpid()))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, stat.S_IMODE(st.st_mode) if st else (mode or 0o600))
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(json.dumps(document, indent=1, sort_keys=True) + "\n")
            stream.flush(); os.fsync(stream.fileno())
        if os.geteuid() == 0 and (st or owner):
            try:
                os.fchown(os.open(tmp, os.O_RDONLY), (st.st_uid if st else owner[0]),
                          (st.st_gid if st else owner[1]))
            except OSError:
                pass
        os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        raise


def observe_plan(args):
    longhorn = pathlib.Path(args.registry_longhorn)
    nfs_path = args.registry_nfs
    if not nfs_path:
        unit = getattr(args, "nfs_unit", "lab-storage-observer-nfs.service")
        result = subprocess.run(["systemctl", "show", "-p", "LoadCredential", "--value", unit],
                                capture_output=True, text=True, check=False)
        for line in result.stdout.splitlines():
            if line.startswith("registry:"):
                nfs_path = line.split(":", 1)[1].split(":", 1)[0]
                break
        if not nfs_path:
            raise SystemExit("NFS registry path not found in unit LoadCredential; pass --registry-nfs")
    nfs = pathlib.Path(nfs_path)
    if not longhorn.is_file() or not nfs.is_file():
        raise SystemExit("registry input missing")
    ldoc = load(longhorn); ndoc = load(nfs)
    binding = {"namespace": NAMESPACE, "claim": CLAIM, "volume": PV, "backend": "longhorn"}
    ldoc.setdefault("users", {})[ADMIN] = {**ldoc.get("users", {}).get(ADMIN, {}), "binding": binding}
    ndoc.get("users", {}).pop(ADMIN, None)
    return {"longhorn_registry": str(longhorn), "nfs_registry": str(nfs),
            "add_binding": binding, "remove_from_nfs": ADMIN,
            "restart": CONTROL_UNITS[-1], "preserved_users": len(ldoc["users"]) - 1,
            "mode_owner_preserved": True}


def observe_execute(args):
    if os.geteuid() != 0:
        raise SystemExit("observe-map --execute requires root")
    if subprocess.run(["hostname"], capture_output=True, text=True).stdout.strip() != args.host:
        raise SystemExit("wrong host")
    plan = observe_plan(args)
    ldoc = load(plan["longhorn_registry"]); ndoc = load(plan["nfs_registry"])
    ldoc.setdefault("users", {})
    entry = ldoc["users"].setdefault(ADMIN, {})
    entry["binding"] = plan["add_binding"]
    ndoc.setdefault("users", {}).pop(ADMIN, None)
    atomic_json(args.registry_longhorn, ldoc)
    atomic_json(plan["nfs_registry"], ndoc)
    for unit in ("lab-storage-observer-longhorn.service", "lab-storage-observer-nfs.service"):
        subprocess.run(["systemctl", "restart", unit], check=True)
    plan["restarted"] = ["lab-storage-observer-longhorn.service", "lab-storage-observer-nfs.service"]
    return plan


def walk_metadata(root, target):
    root = pathlib.Path(root); items = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root); st = path.lstat()
        if stat.S_ISLNK(st.st_mode):
            resolved = path.resolve()
            if root.resolve() not in resolved.parents and resolved != root.resolve():
                raise SystemExit("symlink escapes source: " + str(rel))
            items.append({"path": str(rel), "type": "symlink", "mode": stat.S_IMODE(st.st_mode),
                          "uid": st.st_uid, "gid": st.st_gid, "link": os.readlink(path)})
        elif stat.S_ISDIR(st.st_mode):
            items.append({"path": str(rel), "type": "dir", "mode": stat.S_IMODE(st.st_mode),
                          "uid": st.st_uid, "gid": st.st_gid})
        elif stat.S_ISREG(st.st_mode):
            items.append({"path": str(rel), "type": "file", "mode": stat.S_IMODE(st.st_mode),
                          "uid": st.st_uid, "gid": st.st_gid, "size": st.st_size,
                          "mtime": st.st_mtime_ns})
        else:
            raise SystemExit("unsupported file type: " + str(rel))
    return items


def archive_plan(args):
    source = pathlib.Path(args.source); target = pathlib.Path(args.target)
    if not source.is_dir():
        raise SystemExit("source absent")
    if target.exists() and any(target.iterdir()):
        raise SystemExit("target is non-empty; refusing to mix archives")
    items = walk_metadata(source, target)
    return {"source": str(source), "target": str(target), "items": len(items),
            "metadata": items, "readback": "byte-for-byte, no SHA"}


def copy_archive(source, target):
    source, target = pathlib.Path(source), pathlib.Path(target)
    target.mkdir(parents=True, exist_ok=True)
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source); dest = target / rel
        st = path.lstat()
        if stat.S_ISLNK(st.st_mode):
            os.symlink(os.readlink(path), dest)
        elif stat.S_ISDIR(st.st_mode):
            dest.mkdir(exist_ok=True)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest, follow_symlinks=False)
    return target


def _run(argv, **kwargs):
    result = subprocess.run(argv, capture_output=True, text=True, check=False, **kwargs)
    return result


def _verify_data_mount():
    result = _run(["findmnt", "-n", "-o", "UUID", "-T", DATA_MOUNT])
    if result.returncode != 0 or result.stdout.strip() != DATA_UUID:
        raise SystemExit("/data UUID mismatch; refusing archive")
    result = _run(["findmnt", "-n", "-o", "SOURCE", "-T", DATA_MOUNT])
    if result.returncode != 0 or not result.stdout.strip():
        raise SystemExit("/data mount source unknown; refusing archive")


def _mount_nas(mountpoint):
    result = _run(["mount", "-t", "nfs", "-o", "vers=4.1,hard,timeo=600,retrans=2",
                   NAS_SERVER + ":" + NAS_EXPORT, str(mountpoint)])
    if result.returncode != 0:
        raise SystemExit("NAS mount failed: " + result.stderr[:160])
    check = _run(["findmnt", "-n", "-o", "SOURCE", "-T", str(mountpoint)])
    expected = NAS_SERVER + ":" + NAS_EXPORT
    if check.returncode != 0 or check.stdout.strip() != expected:
        _run(["umount", str(mountpoint)])
        raise SystemExit("mounted source is not exactly " + expected)
    return mountpoint


def _unmount(mountpoint):
    return _run(["umount", str(mountpoint)])


def _still_mounted(mountpoint):
    result = _run(["findmnt", "-M", "-n", str(mountpoint)])
    return result.returncode == 0 and bool(result.stdout.strip())


def archive_execute(args):
    if os.geteuid() != 0:
        raise SystemExit("archive --execute requires root")
    if getattr(args, "source", ARCHIVE_SOURCE) != ARCHIVE_SOURCE:
        raise SystemExit("archive source is fixed to " + ARCHIVE_SOURCE)
    target = str(getattr(args, "target", ""))
    if target and not target.rstrip("/").endswith(ARCHIVE_SUFFIX):
        raise SystemExit("archive target must be the approved NAS platform-backup/legacy-control-r34 path")
    _verify_data_mount()
    mountpoint = pathlib.Path(tempfile.mkdtemp(prefix="r34q-nas-"))
    mounted = False
    try:
        _mount_nas(mountpoint)
        mounted = True
        actual_target = mountpoint / "platform-backup/legacy-control-r34"
        if actual_target.exists() and any(actual_target.iterdir()):
            raise SystemExit("target is non-empty; refusing to mix archives")
        args.target = str(actual_target)
        plan = archive_plan(args)
        copy_archive(ARCHIVE_SOURCE, actual_target)
        for item in plan["metadata"]:
            if item["type"] != "file":
                continue
            if (pathlib.Path(ARCHIVE_SOURCE) / item["path"]).read_bytes() != (actual_target / item["path"]).read_bytes():
                raise SystemExit("archive readback mismatch: " + item["path"])
        atomic_json(actual_target / "SOURCE-METADATA.json", {"admin": ADMIN, "source": ARCHIVE_SOURCE,
                                                             "items": plan["metadata"]})
        atomic_json(actual_target / "ARCHIVE-COMPLETE.json", {"source": ARCHIVE_SOURCE,
                                                              "verified": True})
        plan["archive_complete"] = str(actual_target / "ARCHIVE-COMPLETE.json")
        return plan
    finally:
        if mounted:
            unmount = _unmount(mountpoint)
            if unmount.returncode != 0 or _still_mounted(mountpoint):
                # Keep mountpoint and archive for manual recovery; never rmtree it.
                raise SystemExit("unmount failed (rc=%s); archive kept at %s" %
                                 (unmount.returncode, mountpoint))
        try:
            os.rmdir(mountpoint)
        except OSError:
            raise SystemExit("mountpoint not empty after unmount: " + str(mountpoint))


def retire_plan(args):
    evidence = load(args.evidence)
    missing = [key for key in EVIDENCE if evidence.get(key) is not True]
    whitelist = evidence.get("delete_whitelist") or []
    if missing:
        return {"allowed": False, "reason": "missing RETIRE-READY facts", "missing": missing}
    base = pathlib.PurePosixPath(USERS_BASE)
    base_depth = len(base.parts)
    for path in whitelist:
        raw = pathlib.PurePosixPath(str(path))
        if ".." in raw.parts or not raw.is_absolute():
            return {"allowed": False, "reason": "delete path traversal/relative", "path": path}
        if raw.parts[:base_depth] != base.parts:
            return {"allowed": False, "reason": "delete path outside approved whitelist", "path": path}
        if len(raw.parts) < base_depth + 2 or raw.parts[base_depth] not in (ADMIN32, MEMBER32):
            return {"allowed": False, "reason": "only migrated admin/member objects eligible", "path": path}
        resolved = pathlib.Path(str(path)).resolve(strict=False)
        if resolved != pathlib.Path(raw):
            return {"allowed": False, "reason": "resolved delete path escapes approved object", "path": path}
        if pathlib.Path(str(path)).is_symlink():
            return {"allowed": False, "reason": "delete path is a symlink", "path": path}
    if set(evidence.get("stop_units", [])) & set(FORBIDDEN):
        return {"allowed": False, "reason": "forbidden unit in stop list"}
    unknown = [u for u in evidence.get("stop_units", []) if u not in CONTROL_UNITS + COMPUTE_UNITS]
    if unknown:
        return {"allowed": False, "reason": "unknown units", "units": unknown}
    return {"allowed": True, "control_units": CONTROL_UNITS, "compute_units": COMPUTE_UNITS,
            "delete_whitelist": whitelist, "archive": evidence.get("archive_readback_path")}



def retire_execute(args):
    plan = retire_plan(args)
    if not plan.get("allowed"):
        raise SystemExit("refusing retire: " + plan.get("reason", "gate failed"))
    evidence = load(args.evidence)
    role = evidence.get("role")
    if role not in ("control", "compute"):
        raise SystemExit("retire evidence must declare role control|compute")
    if os.geteuid() != 0:
        raise SystemExit("retire --execute requires root")
    host = subprocess.run(["hostname"], capture_output=True, text=True).stdout.strip()
    allowed_hosts = {"lab-control-01"} if role == "control" else {"lab-t4-01", "lab-t4-02"}
    if host not in allowed_hosts:
        raise SystemExit("retire must run on a host assigned to role " + role)
    units = evidence.get("stop_units") or []
    allowed = CONTROL_UNITS if role == "control" else COMPUTE_UNITS
    if any(unit not in allowed for unit in units):
        raise SystemExit("unit is not allowed for role " + role)
    fragment = evidence.get("exports_fragment")
    export_paths = evidence.get("export_paths") or []
    if role == "compute" and (plan["delete_whitelist"] or fragment or export_paths):
        raise SystemExit("compute retirement may only stop the legacy route unit")
    lines = []
    if role == "control":
        if not fragment:
            raise SystemExit("control retire requires exports_fragment input; phase blocked")
        path = pathlib.Path(fragment)
        if path.is_symlink() or not path.is_file():
            raise SystemExit("exports fragment invalid/symlink")
        if not export_paths or any(not str(item).startswith("/data/") for item in export_paths):
            raise SystemExit("control retire requires exact export_paths under /data")
        lines = path.read_text().splitlines(True)
        matched = [line for line in lines
                   if line.split() and line.split()[0] in set(export_paths)]
        if not matched:
            raise SystemExit("no exact legacy export path matched; phase blocked")
    # Prevalidate every delete path before any service/export mutation.
    targets = []
    for raw in plan["delete_whitelist"]:
        target = pathlib.Path(raw)
        if target.is_symlink() or not target.exists():
            raise SystemExit("delete target missing or symlink: " + raw)
        if ADMIN32 in pathlib.PurePosixPath(raw).parts:
            if any(target.iterdir()):
                raise SystemExit("old admin directory is not empty; refusing retire: " + raw)
        targets.append(target)
    actions = []
    for unit in units:
        result = subprocess.run(["systemctl", "stop", unit], check=False)
        if result.returncode != 0:
            raise SystemExit("failed to stop " + unit)
        state = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, check=False)
        if state.stdout.strip() == "active":
            raise SystemExit(unit + " still active after stop")
        actions.append({"action": "stop", "unit": unit})
    if role == "control":
        kept = [line for line in lines if not (line.split() and line.split()[0] in set(export_paths))]
        tmp = pathlib.Path(fragment).with_name(pathlib.Path(fragment).name + ".r34r")
        tmp.write_text("".join(kept))
        os.replace(tmp, fragment)
        result = subprocess.run(["exportfs", "-ra"], check=False)
        if result.returncode != 0:
            raise SystemExit("exportfs -ra failed after export edit")
        actions.append({"action": "exports", "file": fragment, "paths": export_paths})
    for target in targets:
        shutil.rmtree(target)
        if target.exists():
            raise SystemExit("delete failed: " + str(target))
        actions.append({"action": "delete", "path": str(target)})
    plan["executed"] = True
    plan["actions"] = actions
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("observe-map", "archive"):
        p = sub.add_parser(name)
        p.add_argument("--execute", action="store_true")
        p.add_argument("--host", default="lab-control-01")
        if name == "observe-map":
            p.add_argument("--registry-longhorn", required=True)
            p.add_argument("--registry-nfs")
            p.add_argument("--nfs-unit", default="lab-storage-observer-nfs.service")
        else:
            p.add_argument("--source", default="/data/lab-longhorn-backup")
            p.add_argument("--target", required=True)
    p = sub.add_parser("retire")
    p.add_argument("--evidence", required=True)
    p.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "observe-map":
            plan = observe_execute(args) if args.execute else observe_plan(args)
        elif args.command == "archive":
            plan = archive_execute(args) if args.execute else archive_plan(args)
        else:
            plan = retire_execute(args) if args.execute else retire_plan(args)
    except SystemExit:
        raise
    except Exception as error:  # noqa: BLE001
        raise SystemExit(str(error)[:200])
    print(json.dumps(plan, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

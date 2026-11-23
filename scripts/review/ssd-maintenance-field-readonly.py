#!/usr/bin/env python3
"""One read-only field collection entry: run separately on control and each compute node."""
import argparse, datetime, json, os, pathlib, socket, stat, subprocess, sys

HOSTS = {
    "lab-control-01": ("control", "885c6f80-ad07-4926-a066-46a997e380d8"),
    "lab-t4-01": ("compute", "e69ede81-81a1-4cd4-84e8-53b8fd58148c"),
    "lab-t4-02": ("compute", "c3e7aa37-0c6a-4b76-85f3-e8c98eb691c6"),
}


def run(args, timeout):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
        return {"status": "ok" if result.returncode == 0 else "error",
                "rc": result.returncode, "out": result.stdout.strip()[:8000]}
    except subprocess.TimeoutExpired:
        return {"status": "unknown", "reason": "timeout"}
    except OSError:
        return {"status": "unknown", "reason": "unavailable"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="/data")
    parser.add_argument("--backup-candidate", default="/data/lab-storage-maintenance")
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--output")
    args = parser.parse_args()
    host = socket.gethostname()
    expected = HOSTS.get(host)
    report = {"version": 1, "host": host, "collected_at":
              datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
              "checks": {}, "unknown": []}
    checks = report["checks"]
    if expected is None:
        report["error"] = "host is not a registered lab node"
        print(json.dumps(report, indent=1)); return 2
    role, uuid = expected
    report["role"] = role
    report["registered_uuid"] = uuid
    mount = run(["findmnt", "-J", "-T", args.data, "-o", "TARGET,SOURCE,FSTYPE,UUID,OPTIONS"], args.timeout)
    checks["mount"] = mount
    fs = {}
    try:
        fs = json.loads(mount.get("out", "{}"))["filesystems"][0]
    except (ValueError, KeyError, IndexError):
        pass
    checks["mount_identity"] = {"target": fs.get("target"), "source": fs.get("source"),
                                "fstype": fs.get("fstype"), "uuid": fs.get("uuid"),
                                "options": fs.get("options")}
    checks["mount_matches_registration"] = (fs.get("target") == args.data and fs.get("uuid") == uuid)
    fstab = []
    try:
        for line in pathlib.Path("/etc/fstab").read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            fields = line.split()
            if len(fields) >= 2 and fields[1] == args.data:
                spec = fields[0]
                resolved = None
                try:
                    if spec.startswith("UUID="):
                        candidate = pathlib.Path("/dev/disk/by-uuid", spec[5:])
                    elif spec.startswith("/dev/disk/by-uuid/"):
                        candidate = pathlib.Path(spec)
                    else:
                        candidate = pathlib.Path(spec)
                    resolved = str(candidate.resolve()) if candidate.exists() else None
                except OSError:
                    resolved = None
                fstab.append({"line": line, "resolvesTo": resolved,
                              "matchesMount": bool(resolved and fs.get("source") and resolved == str(pathlib.Path(fs["source"]).resolve()))})
    except OSError:
        fstab = [{"status": "unknown"}]
    checks["fstab"] = fstab
    usage = run(["du", "-sx", "-B1", args.data], max(args.timeout, 120))
    checks["usage"] = usage
    try:
        usage_bytes = int(usage["out"].split()[0]) if usage["status"] == "ok" else None
    except (ValueError, IndexError):
        usage_bytes = None
    checks["source_bytes"] = usage_bytes
    try:
        st = os.statvfs(args.data)
        checks["capacity"] = {"freeBytes": st.f_bavail * st.f_frsize,
                              "totalBytes": st.f_blocks * st.f_frsize}
    except OSError:
        checks["capacity"] = {"status": "unknown"}
    pids = run(["fuser", "-m", args.data], args.timeout)
    consumers = []
    if pids["status"] == "ok":
        for pid in [item for item in pids["out"].split() if item.isdigit()]:
            info = run(["ps", "-o", "pid=,user=,comm=", "-p", pid], args.timeout)
            unit = None
            try:
                for line in pathlib.Path("/proc", pid, "cgroup").read_text().splitlines():
                    if "system.slice/" in line:
                        unit = line.rsplit("/", 1)[-1]
            except OSError:
                unit = None
            consumers.append({"pid": pid, "ps": info.get("out"), "systemdUnit": unit})
    else:
        report["unknown"].append("fuser failed; consumer presence unknown, not assumed empty")
    checks["consumers"] = consumers
    tools = {}
    for tool in ("tune2fs", "e2fsck", "repquota", "quota", "getfacl", "exportfs", "nfs-server", "systemctl"):
        tools[tool] = run(["sh", "-c", "command -v " + tool], args.timeout)
    checks["tools"] = tools
    if role == "control":
        candidate = pathlib.Path(args.backup_candidate)
        entry = {"path": str(candidate), "exists": candidate.is_dir()}
        if candidate.is_dir():
            try:
                st = candidate.stat()
                entry.update({"owner": {"uid": st.st_uid, "gid": st.st_gid,
                                        "mode": oct(stat.S_IMODE(st.st_mode))}})
            except OSError:
                entry["owner"] = None
            entry["mount"] = run(["findmnt", "-J", "-T", str(candidate), "-o", "TARGET,SOURCE,FSTYPE,UUID,OPTIONS"], args.timeout)
            entry["acl"] = run(["getfacl", "-p", str(candidate)], args.timeout)
            try:
                st = os.statvfs(candidate)
                entry["freeBytes"] = st.f_bavail * st.f_frsize
            except OSError:
                entry["freeBytes"] = None
        checks["backupCandidate"] = entry
    if not checks["mount_matches_registration"]:
        report["unknown"].append("mount does not match the registered host/UUID")
    text = json.dumps(report, indent=1, sort_keys=True) + "\n"
    if args.output:
        pathlib.Path(args.output).write_text(text)
    print(text)
    return 0 if checks["mount_matches_registration"] else 2


if __name__ == "__main__":
    sys.exit(main())

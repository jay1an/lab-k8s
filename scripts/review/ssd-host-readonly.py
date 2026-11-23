#!/usr/bin/env python3
"""Read only: verify the compute /data mount and report quota/NFS capabilities."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess

EXPECTED = {
    "lab-t4-01": "e69ede81-81a1-4cd4-84e8-53b8fd58148c",
    "lab-t4-02": "c3e7aa37-0c6a-4b76-85f3-e8c98eb691c6",
}


def command(argv):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=15)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def main():
    host = socket.gethostname().split(".")[0]
    report = {"host": host, "read_only": True, "root": os.geteuid() == 0}
    raw = command(["findmnt", "-J", "-M", "/data", "-o", "TARGET,SOURCE,FSTYPE,UUID,OPTIONS"])
    root_raw = command(["findmnt", "-J", "-T", "/", "-o", "SOURCE,UUID"])
    try:
        data = json.loads(raw)["filesystems"][0]
        root = json.loads(root_raw)["filesystems"][0]
        valid = host in EXPECTED and data.get("target") == "/data" and data.get("uuid") == EXPECTED[host]
        valid = valid and data.get("source") != root.get("source") and data.get("uuid") != root.get("uuid")
    except (TypeError, ValueError, KeyError, IndexError):
        data, valid = {}, False
    report.update({"data_mount": data, "allowed_data_mount": valid})
    if valid and data.get("fstype") == "ext4" and str(data.get("source", "")).startswith("/dev/"):
        text = command(["tune2fs", "-l", data["source"]])
        report["ext4"] = {"status": "ok" if text else "unknown"}
        for line in (text or "").splitlines():
            if line.startswith(("Filesystem features:", "Default mount options:")):
                key, value = line.split(":", 1)
                report["ext4"][key] = value.strip()
        usage = os.statvfs("/data")
        report["available_bytes"] = usage.f_bavail * usage.f_frsize
        helper = Path("/opt/lab-storage/releases/current/quota-helper")
        state = command([str(helper), "state", data["source"]]) if helper.is_file() else None
        try:
            report["kernel_quota"] = json.loads(state) if state else {"status": "unknown", "reason": "trusted helper absent or query unavailable"}
        except ValueError:
            report["kernel_quota"] = {"status": "unknown"}
    report["nfs_server"] = (command(["systemctl", "is-active", "nfs-server"]) or "unknown").strip()
    report["tools"] = {name: bool(shutil.which(name)) for name in ("findmnt", "tune2fs", "exportfs", "mount.nfs")}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())

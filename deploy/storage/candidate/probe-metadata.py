#!/usr/bin/env python3
"""Read-only control-node probe: volumes, quota, identity registry metadata.

Never reads user files, password hashes or private keys. It prints filesystem
and registry metadata only, so the operator can fill real UID/project inputs.
"""
import json, os, pathlib, socket, subprocess, sys

ROOT = pathlib.Path("/data/lab-storage-platform")
HELPER = pathlib.Path("/opt/lab-storage/releases/current/quota-helper")
ENDPOINT = ("172.21.140.132", 8100)


def main():
    report = {"mountpoint": "/data", "root": str(ROOT)}
    try:
        mount = json.loads(subprocess.check_output(["findmnt", "-J", "/data"]))["filesystems"][0]
        filesystem = {key: mount.get(key) for key in ("source", "fstype", "uuid", "options")}
        if not filesystem.get("uuid"):
            try:
                filesystem["uuid"] = subprocess.check_output(
                    ["blkid", "-s", "UUID", "-o", "value", mount.get("source", "")], text=True).strip() or None
            except (OSError, subprocess.CalledProcessError):
                filesystem["uuid"] = None
        report["filesystem"] = filesystem
        report["prjquota"] = "prjquota" in (mount.get("options") or "").split(",")
    except (OSError, subprocess.CalledProcessError, KeyError, IndexError):
        report["filesystem"] = None
    try:
        stat = os.statvfs("/data")
        report["capacity"] = {"totalBytes": stat.f_blocks * stat.f_frsize,
                              "freeBytes": stat.f_bavail * stat.f_frsize}
    except OSError:
        report["capacity"] = None
    report["rootExists"] = ROOT.exists()
    registry = ROOT / ".control" / "registry.json"
    if registry.is_file():
        try:
            document = json.loads(registry.read_text())
            users = document.get("users", {})
            report["registry"] = {"file": str(registry),
                                  "entries": [{"uid": value.get("uid"), "projectId": value.get("project_id"),
                                               "quotaMib": value.get("quota_mib")}
                                              for value in users.values()]}
        except (OSError, ValueError):
            report["registry"] = {"file": str(registry), "error": "unreadable or invalid"}
    else:
        report["registry"] = {"file": str(registry), "exists": False}
    if HELPER.is_file():
        head = HELPER.read_bytes()[:20]
        report["helper"] = {"path": str(HELPER), "elfAmd64": head[:6] == b"\x7fELF\x02\x01" and int.from_bytes(head[18:20], "little") == 62,
                            "executable": os.access(HELPER, os.X_OK)}
    else:
        report["helper"] = {"path": str(HELPER), "exists": False}
    try:
        with socket.create_connection(ENDPOINT, timeout=2):
            report["policyInternal"] = {"endpoint": "%s:%d" % ENDPOINT, "tcp": "reachable"}
    except OSError:
        report["policyInternal"] = {"endpoint": "%s:%d" % ENDPOINT, "tcp": "unreachable"}
    print(json.dumps(report, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

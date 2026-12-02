#!/usr/bin/env python3
"""Read only the legacy admin Home/backup metadata; never read file payloads."""
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import time

HOME = Path("/data/lab-storage-platform/users/913005ccde2e4ecca9878dd770bcaf98/home")
BACKUP = Path("/data/lab-longhorn-backup")


def metadata(path):
    try:
        s = path.lstat()
    except OSError as error:
        return {"exists": False, "error": type(error).__name__}
    kind = "symlink" if stat.S_ISLNK(s.st_mode) else "directory" if stat.S_ISDIR(s.st_mode) else "file"
    return {"exists": True, "kind": kind, "uid": s.st_uid, "gid": s.st_gid,
            "mode": oct(stat.S_IMODE(s.st_mode)), "apparent_bytes": s.st_size}


def inventory(root, maximum=50000, seconds=12):
    info = {"root": str(root), "root_metadata": metadata(root), "complete": False}
    if info["root_metadata"].get("kind") != "directory":
        return info
    deadline = time.monotonic() + seconds
    counts = {"files": 0, "directories": 0, "symlinks": 0, "hidden_entries": 0, "other": 0}
    owners, modes = set(), set()
    apparent = allocated = errors = seen = 0
    def onerror(_):
        nonlocal errors
        errors += 1
    limited = False
    for current, directories, files in os.walk(root, followlinks=False, onerror=onerror):
        for name in directories + files:
            if seen >= maximum or time.monotonic() >= deadline:
                limited = True
                break
            seen += 1
            try:
                s = (Path(current) / name).lstat()
            except OSError:
                errors += 1
                continue
            if name.startswith("."):
                counts["hidden_entries"] += 1
            if stat.S_ISLNK(s.st_mode):
                counts["symlinks"] += 1
            elif stat.S_ISDIR(s.st_mode):
                counts["directories"] += 1
            elif stat.S_ISREG(s.st_mode):
                counts["files"] += 1
                apparent += s.st_size
                allocated += s.st_blocks * 512
            else:
                counts["other"] += 1
            owners.add(f"{s.st_uid}:{s.st_gid}")
            modes.add(oct(stat.S_IMODE(s.st_mode)))
        if limited:
            break
    info.update(counts=counts, owner_pairs=sorted(owners), modes=sorted(modes),
                apparent_bytes=apparent, allocated_bytes=allocated, errors=errors,
                limited=limited, complete=not limited and errors == 0)
    return info


def main():
    if os.geteuid() != 0 or socket.gethostname().split(".")[0] != "lab-control-01":
        raise SystemExit("Run this read-only inventory in the control node's sudo terminal.")
    protected = [Path("/etc/lab-storage/executor.json"), Path("/etc/exports.d"),
                 Path("/etc/systemd/system/lab-nas-legacy-address.service")]
    report = {"version": "r34g-metadata-only", "host": socket.gethostname(),
              "home": inventory(HOME), "legacy_backup": inventory(BACKUP),
              "protected_metadata": {str(path): metadata(path) for path in protected}}
    try:
        result = subprocess.run(["findmnt", "-J", "-M", "/data", "-o", "TARGET,FSTYPE,UUID"],
                                capture_output=True, text=True, timeout=5, check=True)
        report["data_mount"] = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        report["data_mount"] = {"error": type(error).__name__}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Maintain the dedicated GPU collector ACL on the two T4 nodes."""

import argparse
import fcntl
import grp
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import tempfile


NODES = {"lab-t4-01", "lab-t4-02"}
GID = 63001
GROUP = "lab-gpu-collector"
DIRECTORY = Path("/var/lib/kubelet/pod-resources")
SOCKET = DIRECTORY / "kubelet.sock"
NAME = "lab-gpu-podresources-repair"
HELPER = Path(f"/usr/local/libexec/{NAME}.py")
SYSTEMD = Path("/etc/systemd/system")
SERVICE = f"""[Unit]
Description=Restore the lab GPU collector kubelet socket ACL
After=kubelet.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 {HELPER} --repair
NoNewPrivileges=true
ProtectHome=true
ProtectSystem=full
"""
TIMER = f"""[Unit]
Description=Check the lab GPU collector kubelet socket ACL

[Timer]
OnBootSec=30s
OnUnitActiveSec=30s
AccuracySec=3s
Unit={NAME}.service

[Install]
WantedBy=timers.target
"""
CONNECT = """import socket, sys
with socket.socket(socket.AF_UNIX) as client:
    client.settimeout(2)
    client.connect(sys.argv[1])
"""


def command(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=15).stdout


def host():
    node = socket.gethostname().split(".", 1)[0]
    if node not in NODES or os.geteuid() != 0:
        raise ValueError("Run with sudo on lab-t4-01 or lab-t4-02")
    group = grp.getgrgid(GID)
    if group.gr_name != GROUP or group.gr_mem:
        raise ValueError("Unexpected GPU collector OS group")
    return node


def read_acl(path):
    text = command("/usr/bin/getfacl", "-cpn", str(path))
    entries = {}
    for line in text.splitlines():
        entry = line.split("#", 1)[0].strip()
        if entry:
            tag, permissions = entry.rsplit(":", 1)
            entries[tag] = permissions
    return entries


def expected_acl(entries, basic, grant):
    if any(entries.get(key) != value for key, value in basic.items()):
        raise ValueError("Unexpected base owner/group/other ACL")
    if entries.keys() - (basic.keys() | {f"group:{GID}", "mask:"}):
        raise ValueError("Additional ACLs are present; preserve their effect")
    mask = entries.get("mask:", "---")
    if "mask:" in entries and any(c != "-" and c != m for c, m in zip(basic["group:"], mask)):
        raise ValueError("Existing ACL mask restricts the original owning group")
    group = entries.get(f"group:{GID}", "---")
    return all(item == "-" or item == a == b for item, a, b in zip(grant, group, mask))


def identity(path, kind):
    info = path.lstat()
    if (info.st_uid, info.st_gid) != (0, 0) or not kind(info.st_mode):
        raise ValueError(f"Unexpected ownership or file type at {path}")
    return info.st_dev, info.st_ino


def reconcile(probe=False):
    specs = (
        (DIRECTORY, stat.S_ISDIR, {"user:": "rwx", "group:": "r-x", "other:": "---"}, "r-x"),
        (SOCKET, stat.S_ISSOCK, {"user:": "rwx", "group:": "r-x", "other:": "r-x"}, "rwx"),
    )
    try:
        observed = [identity(path, kind) for path, kind, _, _ in specs]
    except FileNotFoundError:
        return None
    valid = [expected_acl(read_acl(path), basic, grant) for path, _, basic, grant in specs]
    changed = []
    for (path, kind, basic, grant), current, present in zip(specs, observed, valid, strict=True):
        if identity(path, kind) != current:
            raise ValueError(f"{path} changed during ACL verification; retry on the next tick")
        if not present:
            command("/usr/bin/setfacl", "-m", f"g:{GID}:{grant}", str(path))
            changed.append(path.name)
        if not expected_acl(read_acl(path), basic, grant):
            raise ValueError(f"Collector ACL is still ineffective at {path}")
    if changed or probe:
        command("/usr/bin/setpriv", "--reuid", "65532", "--regid", "65532",
                "--groups", str(GID), "/usr/bin/python3", "-c", CONNECT, str(SOCKET))
    return changed


def install_file(path, data, mode):
    if path.exists() or path.is_symlink():
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_gid != 0
                or stat.S_IMODE(info.st_mode) != mode or path.read_bytes() != data):
            raise ValueError(f"Keep existing file for review: {path}")
        return
    with tempfile.NamedTemporaryFile(dir=path.parent) as staged:
        staged.write(data)
        staged.flush()
        os.fchmod(staged.fileno(), mode)
        os.link(staged.name, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--install", action="store_true")
    mode.add_argument("--repair", action="store_true")
    args = parser.parse_args()
    node = host()
    with Path(f"/run/lock/{NAME}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        changed = reconcile(probe=args.install)
        if changed is None and args.install:
            raise ValueError("The kubelet socket must exist before installing")
    if args.install:
        HELPER.parent.mkdir(mode=0o755, exist_ok=True)
        install_file(HELPER, Path(__file__).read_bytes(), 0o755)
        install_file(SYSTEMD / f"{NAME}.service", SERVICE.encode(), 0o644)
        install_file(SYSTEMD / f"{NAME}.timer", TIMER.encode(), 0o644)
        command("/usr/bin/systemctl", "daemon-reload")
        command("/usr/bin/systemctl", "enable", "--now", f"{NAME}.timer")
        command("/usr/bin/systemctl", "is-active", f"{NAME}.timer")
        print(json.dumps({"node": node, "socket_connected": True, "timer_active": True,
                          "acl_repaired": changed}))
    elif changed:
        print(json.dumps({"node": node, "socket_connected": True, "acl_repaired": changed}))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(f"GPU ACL repair stopped: {error}") from None

"""Two-phase, dedicated-fixture NFS verification; never mounts, creates Pods, or removes user data."""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import stat
import subprocess
import sys
import uuid

from storage import config, run, strict_json


def mount(path):
    value = json.loads(run(["findmnt", "-J", "-T", str(path), "-o", "ID,TARGET,SOURCE,FSTYPE,OPTIONS"]))["filesystems"][0]
    if value["target"] != str(path) or value["fstype"] not in ("nfs", "nfs4"):
        raise ValueError("each supplied path must be a dedicated NFS mountpoint")
    return value


def exclusive(path, data):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data); stream.flush(); os.fsync(stream.fileno())


def read_marker(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > 4096:
            raise ValueError("unexpected marker")
        return stream.read()


def bounded_fill(path, maximum):
    """Accept only EDQUOT; ENOSPC/network/read-only errors are not quota proof."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    total, error = 0, None
    try:
        while total < maximum:
            size = min(1048576, maximum - total)
            total += os.write(fd, b"q" * size)
            os.fsync(fd)  # flush delayed NFS errors before reporting success
    except OSError as failure:
        error = failure.errno
    finally:
        try:
            os.close(fd)
        finally:
            os.unlink(path)  # only our O_EXCL-created file, never a supplied tree
    if error != errno.EDQUOT:
        raise RuntimeError("no EDQUOT before the configured write bound; quota acceptance failed")
    return total


def worker(mode, payload):
    p = json.loads(payload)
    root = Path(p["home"]) / p["run"]
    if mode == "write":
        root.mkdir(mode=0o700)
        token = secrets.token_bytes(64)
        exclusive(root / "checkpoint", token)
        total = bounded_fill(root / "quota-fill", p["maximum"])
        # Distinct user's home must deny creation. An unexpected success removes
        # only this fixture's new probe and then fails, never opening an existing file.
        other = Path(p["other"]) / (p["run"] + "-cross-owner")
        try:
            exclusive(other, b"must not be allowed")
        except OSError as error:
            if error.errno != errno.EACCES:
                raise
        else:
            other.unlink(); raise RuntimeError("cross-owner write succeeded")
        try:
            os.listdir(p["other"])
        except OSError as error:
            if error.errno != errno.EACCES:
                raise
        else:
            raise RuntimeError("cross-owner directory read succeeded")
        for public in p["public"]:
            target = Path(public) / "acceptance-probe" / p["run"]
            try:
                exclusive(target, b"must be read-only")
            except OSError as error:
                if error.errno != errno.EROFS:
                    raise RuntimeError("public RO proof requires EROFS, not merely Unix permission denial") from error
            else:
                target.unlink(); raise RuntimeError("public NFS server accepted a write")
        return {"sha256": hashlib.sha256(token).hexdigest(), "bytesBeforeEDQUOT": total}
    token = read_marker(root / "checkpoint")
    if hashlib.sha256(token).hexdigest() != p["sha256"]:
        raise RuntimeError("persistent checkpoint changed")
    if mode == "cleanup":
        if set(os.listdir(root)) != {"checkpoint"}:
            raise ValueError("unexpected test directory contents; refusing cleanup")
        (root / "checkpoint").unlink(); root.rmdir()
    return {"retained": True}


def child(mode, u, payload):
    value = run([sys.executable, str(Path(__file__).resolve()), "_worker", mode, json.dumps(payload)],
        user=u["uid"], group=u["uid"], extra_groups=[], cwd="/")
    return json.loads(value)


def write_receipt(path, value):
    content = (json.dumps(value, indent=2) + "\n").encode()
    exclusive(path, content)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "_worker":
        if os.geteuid() < 10000 or os.geteuid() == 65534:
            raise ValueError("worker must run as the fixture owner, never root/anonymous")
        print(json.dumps(worker(sys.argv[2], sys.argv[3]))); return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("write", "verify", "cleanup"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--home-a", type=Path, required=True)
    parser.add_argument("--home-b", type=Path, required=True)
    parser.add_argument("--datasets", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--max-write-mib", type=int, default=128)
    args = parser.parse_args()
    c = config(strict_json(args.config.read_text()))
    if platform.system() != "Linux" or os.geteuid() != 0 or c["purpose"] != "acceptance" or len(c["users"]) != 2:
        raise ValueError("Linux client root and exactly two dedicated acceptance users required")
    paths = [args.home_a, args.home_b, args.datasets, args.models]
    if len(set(paths)) != 4 or not all(p.is_absolute() and p == p.resolve() for p in paths):
        raise ValueError("distinct canonical NFS mountpoints required")
    mounts = [mount(p) for p in paths]
    for u, path, mounted in zip(c["users"], paths[:2], mounts[:2]):
        expected = c["nfs_server"] + ":" + c["storage_root"] + "/users/" + uuid.UUID(u["id"]).hex + "/home"
        if mounted["source"] != expected:
            raise ValueError("NFS home mount is not bound to the configured owner")
        st = path.stat()
        if (st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode)) != (u["uid"], u["uid"], 0o700):
            raise ValueError("NFS home ownership/mode differs")
    for kind, mounted in zip(("datasets", "models"), mounts[2:]):
        if mounted["source"] != c["nfs_server"] + ":" + c["storage_root"] + "/public/" + kind:
            raise ValueError("public mount source differs")
        if "ro" in mounted["options"].split(","):
            raise ValueError("mount public test exports with rw to prove server RO, not just client RO")
    fingerprint = hashlib.sha256(json.dumps(c, sort_keys=True).encode()).hexdigest()
    if args.mode == "write":
        if not 1 <= args.max_write_mib <= 1024:
            raise ValueError("bounded acceptance write budget required")
        record = {"version": 1, "configSha256": fingerprint, "mounts": mounts[:2], "users": [],
            "scope": "NFS-only; full Kubernetes workspace lifecycle must be separately verified"}
        for index, u in enumerate(c["users"]):
            maximum = (u["quota_mib"] + 8) * 1048576
            if maximum > args.max_write_mib * 1048576:
                raise ValueError("fixture capacity exceeds acceptance write budget")
            run_id = ".lab-storage-accept-" + secrets.token_hex(12)
            payload = {"home": str(paths[index]), "other": str(paths[1-index]), "public": list(map(str, paths[2:])),
                "run": run_id, "maximum": maximum}
            result = child("write", u, payload)
            record["users"].append({"id": u["id"], "run": run_id, **result})
        write_receipt(args.receipt, record)
        print("NFS EDQUOT, owner isolation and server RO passed. Checkpoints retained; remount/recreate clients before verify.")
    else:
        record = strict_json(args.receipt.read_text())
        if record["version"] != 1 or record["configSha256"] != fingerprint or len(record["users"]) != 2:
            raise ValueError("receipt/config mismatch")
        for index, (u, saved) in enumerate(zip(c["users"], record["users"])):
            if saved["id"] != u["id"] or not re.fullmatch(r"\.lab-storage-accept-[a-f0-9]{24}", saved["run"]):
                raise ValueError("unexpected fixture identity")
            if args.mode == "verify" and mounts[index]["id"] == record["mounts"][index]["id"]:
                raise ValueError("home mount was not recreated; retention is not yet verified")
            child("cleanup" if args.mode == "cleanup" else "verify", u,
                {"home": str(paths[index]), "run": saved["run"], "sha256": saved["sha256"]})
        print("Owned checkpoints retained after NFS mount recreation." if args.mode == "verify" else "Only receipt-owned checkpoint files/directories removed; storage/PVCs retained.")


if __name__ == "__main__":
    main()

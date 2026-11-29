#!/usr/bin/env python3
"""Replace one prepared helper and its existing pack metadata; never restart services."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import socket
import tempfile

PACK = Path("/data/lab-candidate-r8/runtime-pack")
FILES = {"helper": "bin/lab-policy-helper", "manifest": "manifest.json", "sums": "SHA256SUMS"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def desired(bundle, plan):
    before = {key: (bundle / "before" / key).read_bytes() for key in FILES}
    if any(digest(data) != plan["files"][key]["old_digest"] for key, data in before.items()):
        raise ValueError("the prepared backup changed")
    helper = bundle / "bin/lab-policy-helper"
    if helper.is_symlink():
        raise ValueError("refuse a symlink helper payload")
    payload = helper.read_bytes()
    if payload[:6] != b"\x7fELF\x02\x01" or int.from_bytes(payload[18:20], "little") != 62:
        raise ValueError("the helper must be a linux/amd64 ELF")
    new_digest = digest(payload)
    if new_digest != plan["new_digest"]:
        raise ValueError("the accepted helper payload changed")
    manifest = json.loads(before["manifest"])
    if manifest["files"][FILES["helper"]] != plan["files"]["helper"]["old_digest"]:
        raise ValueError("the previous helper metadata differs from its file")
    manifest["files"][FILES["helper"]] = new_digest
    manifest.setdefault("componentUpdates", {})[FILES["helper"]] = {"sourceRef": plan["source_ref"], "release": "R28F"}
    sums, count = re.subn(rb"(?m)^[a-f0-9]{64}(  bin/lab-policy-helper)$",
                         new_digest.encode() + rb"\1", before["sums"])
    if count != 1:
        raise ValueError("expected exactly one existing helper checksum entry")
    return before, {"helper": payload, "manifest": (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode(), "sums": sums}


def inspect(bundle):
    plan = json.loads((bundle / "PLAN.json").read_text())
    if plan["stage"] != "r28-helper-only" or plan["pack"] != str(PACK) or PACK.resolve() != PACK:
        raise ValueError("unexpected update scope")
    if set(plan["files"]) != set(FILES):
        raise ValueError("unexpected file set")
    before, after = desired(bundle, plan)
    current = {}
    for key, name in FILES.items():
        target = PACK / name
        if target.is_symlink() or target.resolve() != target:
            raise ValueError("refuse redirected target paths")
        info = target.stat()
        expected = plan["files"][key]
        if [info.st_uid, info.st_gid, info.st_mode & 0o7777] != [expected["uid"], expected["gid"], expected["mode"]]:
            raise ValueError("protected file ownership/mode changed")
        current[key] = digest(target.read_bytes())
        if current[key] not in (expected["old_digest"], digest(after[key])):
            raise ValueError("a protected file changed outside this update")
    return plan, before, after, all(current[k] == digest(after[k]) for k in FILES)


def atomic_write(path, data, info):
    fd, name = tempfile.mkstemp(prefix=".helper-r28-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), info["mode"])
            if (os.fstat(stream.fileno()).st_uid, os.fstat(stream.fileno()).st_gid) != (info["uid"], info["gid"]):
                os.fchown(stream.fileno(), info["uid"], info["gid"])
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def replace_files(pack, plan, before, after):
    try:
        for key, name in FILES.items():
            atomic_write(pack / name, after[key], plan["files"][key])
    except BaseException:
        failures = []
        for key, name in FILES.items():
            try:
                atomic_write(pack / name, before[key], plan["files"][key])
            except BaseException:
                failures.append(name)
        if failures:
            raise RuntimeError("update failed; backups retained; rollback incomplete: " + ", ".join(failures))
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--execute", action="store_true")
    args = p.parse_args()
    if socket.gethostname().split(".")[0] != "lab-control-01" or platform.machine() != "x86_64":
        raise ValueError("this package is for lab-control-01 / amd64")
    bundle = args.bundle.resolve(strict=True)
    plan, before, after, already = inspect(bundle)
    if not args.execute:
        print(json.dumps({"checked": True, "helper_updated": already, "executed": False}))
        return
    if os.geteuid() != 0:
        raise ValueError("protected runtime-pack files require sudo in the operator terminal")
    directory = os.open(PACK / "bin", os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan, before, after, already = inspect(bundle)
        if not already:
            replace_files(PACK, plan, before, after)
        _, _, _, installed = inspect(bundle)
        if not installed:
            raise RuntimeError("installed file metadata does not match the prepared update")
        result = {"helper_updated": True, "already_updated": already, "services_restarted": False,
                  "workspaces_restarted": False, "source_ref": plan["source_ref"]}
        marker = bundle / "checks/updated.json"
        marker.write_text(json.dumps(result, indent=2) + "\n")
        marker.chmod(0o644)
        print(json.dumps(result))
    finally:
        os.close(directory)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, RuntimeError) as exc:
        raise SystemExit("Helper update stopped: " + str(exc))

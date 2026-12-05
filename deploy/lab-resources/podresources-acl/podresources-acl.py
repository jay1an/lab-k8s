#!/usr/bin/env python3
"""One-shot PodResources ACL grant/revoke for lab-gpu-collector:63001.

Numeric ACLs and masks are used. Grant saves original ACL text and inode/dev.
Revoke always restores the directory ACL; an original socket is restored by inode,
a replaced/new socket is protected (only g:63001 removed, old ACL never applied).
"""
import argparse, grp, json, os, pathlib, re, shutil, stat, subprocess, sys
import json, os, pathlib, re, stat, subprocess, sys

DIR = "/var/lib/kubelet/pod-resources"
SOCKET = "/var/lib/kubelet/pod-resources/kubelet.sock"
STATE = "/run/lab-gpu-podresources-acl.json"
GROUP_NAME = "lab-gpu-collector"
GROUP_ID = 63001
ACL_BIN = "setfacl"
GETFACL_BIN = "getfacl"


def run(args, data=None):
    return subprocess.run(args, input=data, capture_output=True, text=True, check=False)


def acl_text(path):
    result = run([GETFACL_BIN, "-n", "-p", path])
    if result.returncode != 0:
        raise SystemExit("getfacl failed for %s: %s" % (path, result.stderr.strip()[:120]))
    return result.stdout


def acl_lines(text):
    for raw in text.splitlines():
        body = raw.split("#", 1)[0].strip()
        effective = re.search(r"#effective:([rwx-]{3})", raw)
        if body:
            yield body, effective.group(1) if effective else None


def acl_effective(path, gid):
    entry = mask = inline = None
    for line, effective in acl_lines(acl_text(path)):
        match = re.match(r"^group:(\d+):([rwx-]{3})$", line)
        if match and int(match.group(1)) == gid:
            entry = match.group(2); inline = effective
        match = re.match(r"^mask::([rwx-]{3})$", line)
        if match:
            mask = match.group(1)
    if entry is None:
        return None
    if inline is not None:
        return inline
    if mask is not None:
        return "".join(c if m in "rwx" else "-" for c, m in zip(entry, mask))
    return entry


def has_effective(path, gid, need):
    effective = acl_effective(path, gid)
    return effective is not None and all(ch in effective for ch in need)


def mask_line(path):
    for line, _ in acl_lines(acl_text(path)):
        if line.startswith("mask::"):
            return line
    return None


def inspect(path):
    st = os.lstat(path)
    return {"path": path, "uid": st.st_uid, "gid": st.st_gid,
            "mode": oct(stat.S_IMODE(st.st_mode)), "dev": st.st_dev, "ino": st.st_ino,
            "ctime_ns": st.st_ctime_ns,
            "is_symlink": stat.S_ISLNK(st.st_mode), "is_dir": stat.S_ISDIR(st.st_mode),
            "is_socket": stat.S_ISSOCK(st.st_mode)}


def preflight(gid):
    group = grp.getgrgid(gid)
    if group.gr_name != GROUP_NAME:
        raise SystemExit("dedicated group must be %s:%d, got %s:%d" %
                         (GROUP_NAME, GROUP_ID, group.gr_name, gid))
    if not os.path.isdir(DIR):
        raise SystemExit("directory missing: " + DIR)
    d = inspect(DIR)
    if d["is_symlink"] or not d["is_dir"] or d["uid"] != 0 or d["gid"] != 0:
        raise SystemExit("directory is not a root:root real directory: %s" % d)
    if not os.path.exists(SOCKET):
        raise SystemExit("kubelet socket missing: " + SOCKET)
    s = inspect(SOCKET)
    if s["is_symlink"] or not s["is_socket"]:
        raise SystemExit("socket path is not a real Unix socket: %s" % s)
    if s["uid"] != 0 or s["gid"] != 0:
        raise SystemExit("socket ownership is not root:root: %s" % s)
    return {"gid": gid, "group": GROUP_NAME, "directory": d, "socket": s,
            "effective_dir": acl_effective(DIR, gid),
            "effective_socket": acl_effective(SOCKET, gid)}


def save_state(gid, originals, socket_after):
    path = pathlib.Path(STATE)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump({"gid": gid, "originals": originals, "socket_after": socket_after}, stream)
        stream.flush(); os.fsync(stream.fileno())
    os.replace(tmp, path)
    os.chmod(path, 0o600)


def restore(path, text):
    result = run([ACL_BIN, "--restore=-"], data=text)
    if result.returncode != 0:
        raise SystemExit("ACL restore failed for %s: %s" % (path, result.stderr.strip()[:120]))


def remove_group(path, gid):
    if acl_effective(path, gid) is None:
        return
    result = run([ACL_BIN, "-x", "g:%d" % gid, path])
    if result.returncode != 0:
        raise SystemExit("setfacl -x failed for %s: %s" % (path, result.stderr.strip()[:120]))
    if acl_effective(path, gid) is not None:
        raise SystemExit("group ACL still present after revoke: " + path)


def apply(gid):
    if os.geteuid() != 0:
        raise SystemExit("apply requires root")
    if pathlib.Path(STATE).exists():
        raise SystemExit("ACL grant already recorded; refusing duplicate apply and preserving first backup")
    preflight(gid)
    originals = {}
    for path in (DIR, SOCKET):
        originals[path] = {"acl": acl_text(path), "dev": os.lstat(path).st_dev,
                           "ino": os.lstat(path).st_ino, "mask": mask_line(path)}
    # Save the original ACLs before the first mutation. If this fails, neither path changes.
    try:
        save_state(gid, originals, None)
    except OSError as error:
        raise SystemExit("cannot save original ACL state; no permissions changed: %s" % error)
    changed = []
    try:
        for path, need in ((DIR, "r-x"), (SOCKET, "rwx")):
            changed.append(path)
            result = run([ACL_BIN, "-m", "g:%d:%s" % (gid, need), path])
            if result.returncode != 0:
                raise SystemExit("setfacl failed for %s: %s" % (path, result.stderr.strip()[:120]))
        if not has_effective(DIR, gid, "rx") or not has_effective(SOCKET, gid, "rwx"):
            raise SystemExit("masked ACL verification failed: dir=%s socket=%s" %
                             (acl_effective(DIR, gid), acl_effective(SOCKET, gid)))
        after_socket = inspect(SOCKET)
        try:
            save_state(gid, originals, {"dev": after_socket["dev"], "ino": after_socket["ino"],
                                        "ctime_ns": after_socket["ctime_ns"]})
        except OSError as error:
            raise OSError("post-grant state write failed; rolling back: %s" % error)
    except (SystemExit, OSError) as error:
        restored = []
        try:
            for path in changed:
                restore(path, originals[path]["acl"])
                restored.append(path)
        except SystemExit as rollback_error:
            raise SystemExit("ACL rollback failed; backup kept at %s: %s" % (STATE, rollback_error))
        try:
            pathlib.Path(STATE).unlink()
        except OSError:
            pass
        if isinstance(error, OSError):
            raise SystemExit(str(error))
        raise
    return {"gid": gid, "effective_dir": acl_effective(DIR, gid),
            "effective_socket": acl_effective(SOCKET, gid), "state": STATE, "one_shot": True}


def revoke(gid):
    if os.geteuid() != 0:
        raise SystemExit("revoke requires root")
    group = grp.getgrgid(gid)
    if group.gr_name != GROUP_NAME:
        raise SystemExit("dedicated group must be %s:%d" % (GROUP_NAME, GROUP_ID))
    state = pathlib.Path(STATE)
    if not state.is_file():
        raise SystemExit("no saved ACL state; grant must be applied before revoke")
    saved = json.loads(state.read_text())
    originals = saved.get("originals") or {}
    warnings = []
    dir_saved = originals.get(DIR)
    if not dir_saved:
        raise SystemExit("saved state lacks directory ACL")
    current_dir = inspect(DIR)
    if current_dir["dev"] == dir_saved["dev"] and current_dir["ino"] == dir_saved["ino"]:
        restore(DIR, dir_saved["acl"])
        if mask_line(DIR) != dir_saved.get("mask"):
            raise SystemExit("directory ACL mask was not restored")
    else:
        remove_group(DIR, gid)
        warnings.append("directory inode changed; restored group removal only")
    if os.path.exists(SOCKET):
        sock_saved = originals.get(SOCKET)
        after = saved.get("socket_after") or {}
        current = inspect(SOCKET)
        same_socket = (sock_saved and after and current["dev"] == after.get("dev")
                       and current["ino"] == after.get("ino")
                       and current["ctime_ns"] == after.get("ctime_ns"))
        if same_socket:
            restore(SOCKET, sock_saved["acl"])
            if mask_line(SOCKET) != sock_saved.get("mask"):
                raise SystemExit("socket ACL mask was not restored")
        elif current["is_socket"]:
            # New socket after kubelet restart: preserve every ACL entry untouched.
            warnings.append("socket replaced; new socket ACL left unchanged")
        else:
            warnings.append("socket path is no longer a socket; left untouched")
    else:
        warnings.append("socket absent; directory ACL restored")
    if acl_effective(DIR, gid) is not None:
        raise SystemExit("directory still grants g:%d after revoke" % gid)
    state.unlink()
    return {"revoked_gid": gid, "directory_restored": True, "warnings": warnings, "one_shot": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "apply", "revoke"))
    parser.add_argument("--gid", type=int, default=GROUP_ID)
    args = parser.parse_args()
    if shutil.which(ACL_BIN) is None or shutil.which(GETFACL_BIN) is None:
        print("acl tools missing (install acl on the node)", file=sys.stderr)
        return 3
    try:
        if args.command == "check":
            state = preflight(args.gid)
            state["ok"] = has_effective(DIR, args.gid, "rx") and has_effective(SOCKET, args.gid, "rwx")
            print(state)
            return 0 if state["ok"] else 2
        print(apply(args.gid) if args.command == "apply" else revoke(args.gid))
        return 0
    except SystemExit as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

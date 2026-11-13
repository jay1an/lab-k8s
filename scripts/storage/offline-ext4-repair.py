"""Back up a reviewed ext4 data mount and enable project quota during maintenance."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import pwd
import re
import shutil
import stat
import subprocess
import tempfile
import time


ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
FSTAB = Path("/etc/fstab")
BACKUPS = Path("/var/backups")
CRON = "database-backup"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(args, **kwargs):
    return subprocess.run([str(a) for a in args], env=ENV, check=True, **kwargs)


def read(args):
    return run(args, capture_output=True, text=True).stdout


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def mount_details(flag, path):
    result = json.loads(read(["findmnt", "-Jl", flag, path,
                              "-o", "TARGET,SOURCE,UUID,FSTYPE,OPTIONS,MAJ:MIN,FSROOT"]))
    entries = result["filesystems"]
    require(len(entries) == 1, "expected exactly one filesystem")
    return entries[0]


def data_mount(plan):
    info = mount_details("--mountpoint", plan["mountpoint"])
    require((info["source"], info["uuid"], info["fstype"], info["fsroot"])
            == (plan["device"], plan["uuid"], "ext4", "/"), "data device identity changed")
    return info


def fstab_with_quota(raw, target, source):
    lines = raw.decode().splitlines(keepends=True)
    matches = []
    for index, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        tokens = list(re.finditer(r"\S+", line))
        if len(tokens) < 2 or tokens[1].group() != target:
            continue
        require(len(tokens) >= 4 and tokens[0].group() == source and tokens[2].group() == "ext4",
                "fstab data entry differs from reviewed source")
        options = tokens[3]
        require(options.group() == "defaults", "unexpected data mount options")
        lines[index] = line[:options.end()] + ",prjquota" + line[options.end():]
        matches.append(index)
    require(len(matches) == 1, "expected a single fstab data entry")
    return "".join(lines).encode()


def kube(plan, *args):
    config = Path(pwd.getpwnam(plan["operator"]).pw_dir) / ".kube/config"
    command = ["/usr/bin/kubectl", "--kubeconfig", config, "--context", plan["context"], "-n", plan["namespace"],
               "--request-timeout=20s", *args]
    if os.geteuid() == 0:
        command = ["/usr/sbin/runuser", "-u", plan["operator"], "--", *command]
    return read(command)


def cronjob(plan):
    obj = json.loads(kube(plan, "get", "cronjob", CRON, "-o", "json"))
    meta = obj["metadata"]
    require(meta["uid"] == plan["cronUid"] and
            meta["labels"].get("app.kubernetes.io/managed-by") == "lab-auth-platform",
            "backup CronJob identity changed")
    return obj


def suspend(plan, previous, desired):
    obj = cronjob(plan)
    require(obj["spec"].get("suspend") is previous, "backup CronJob suspension changed")
    patch = [
        {"op": "test", "path": "/metadata/uid", "value": plan["cronUid"]},
        {"op": "test", "path": "/metadata/resourceVersion", "value": obj["metadata"]["resourceVersion"]},
        {"op": "test", "path": "/spec/suspend", "value": previous},
        {"op": "replace", "path": "/spec/suspend", "value": desired},
    ]
    kube(plan, "patch", "cronjob", CRON, "--type=json", "-p", json.dumps(patch))


def drain_backup(plan):
    def has_claim(spec):
        return any(v.get("persistentVolumeClaim", {}).get("claimName") == plan["backupClaim"]
                   for v in spec.get("volumes", []))

    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        obj = cronjob(plan)
        require(obj["spec"].get("suspend") is True, "backup schedule resumed unexpectedly")
        pods = json.loads(kube(plan, "get", "pods", "-o", "json"))["items"]
        jobs = json.loads(kube(plan, "get", "jobs", "-o", "json"))["items"]
        live_pods = any(has_claim(p["spec"]) and p["status"].get("phase") not in ("Succeeded", "Failed")
                        for p in pods)
        live_jobs = any(has_claim(j["spec"]["template"]["spec"]) and not any(
            c["type"] in ("Complete", "Failed") and c["status"] == "True"
            for c in j.get("status", {}).get("conditions", [])) for j in jobs)
        if not live_pods and not live_jobs and not obj.get("status", {}).get("active"):
            return
        time.sleep(3)
    raise RuntimeError("backup consumers did not finish")


def visible_mounts(major_minor):
    """Inspect mount namespaces, including kubelet bind mounts of this device."""
    seen, targets = set(), set()
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            namespace = os.readlink(proc / "ns/mnt")
            if namespace in seen:
                continue
            content = (proc / "mountinfo").read_text()
        except (FileNotFoundError, ProcessLookupError):
            continue
        seen.add(namespace)
        for line in content.splitlines():
            fields = line.split()
            if fields[2] == major_minor:
                targets.add(fields[4])
    return targets


def require_idle(target, major_minor):
    require(visible_mounts(major_minor) == {target}, "another mount still references the data device")
    require(not any(line.split()[4].startswith(target + "/")
                    for line in Path("/proc/self/mountinfo").read_text().splitlines()),
            "a nested mount is still present under the data mount")
    proc = subprocess.run(["fuser", "-mM", target], env=ENV, capture_output=True)
    require(proc.returncode == 1 and not proc.stdout and not proc.stderr,
            "data mount has open users or fuser could not inspect it")


def check_quota_features(plan, enabled):
    details = {}
    for line in read(["tune2fs", "-l", plan["device"]]).splitlines():
        key, sep, value = line.partition(":")
        if sep:
            details[key] = value.strip()
    require(details.get("Filesystem UUID") == plan["uuid"], "on-disk UUID differs")
    features = set(details["Filesystem features"].split())
    inode = int(details.get("Project quota inode", 0))
    if enabled:
        require({"project", "quota"} <= features and inode > 0, "project quota inode missing after conversion")
    else:
        require(not ({"project", "quota"} & features) and inode == 0, "initial ext4 quota state changed")


def compare_backup(source, target):
    # --delete is only in this read-only comparison to detect extra backup files.
    changed = read(["rsync", "-aHAXSx", "--numeric-ids", "--dry-run", "--checksum",
                    "--delete", "--itemize-changes", "--out-format=%i", "--", source, target])
    require(not changed.strip(), "backup comparison found differing files or metadata")


def atomic_fstab(previous, new):
    require(FSTAB.read_bytes() == previous, "fstab changed since review")
    metadata = FSTAB.lstat()
    require(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == 0 and metadata.st_nlink == 1,
            "unexpected fstab ownership or type")
    with tempfile.NamedTemporaryFile(dir=FSTAB.parent, delete=False) as handle:
        candidate = Path(handle.name)
        try:
            handle.write(new)
            handle.flush()
            os.fchown(handle.fileno(), metadata.st_uid, metadata.st_gid)
            os.fchmod(handle.fileno(), stat.S_IMODE(metadata.st_mode))
            os.fsync(handle.fileno())
            read(["findmnt", "--verify", "--tab-file", candidate])
            require(FSTAB.read_bytes() == previous, "fstab changed during verification")
            os.replace(candidate, FSTAB)
            fd = os.open(FSTAB.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            candidate.unlink(missing_ok=True)


def preflight(plan):
    mount = data_mount(plan)
    require("rw" in mount["options"].split(",") and "prjquota" not in mount["options"].split(","),
            "data mount options changed")
    disk = mount_details("--target", BACKUPS)
    require(disk["source"] == plan["backupDevice"] and disk["maj:min"] != mount["maj:min"],
            "backup filesystem identity changed")
    data_parent = read(["lsblk", "-nd", "-o", "PKNAME", plan["device"]]).strip()
    backup_parent = read(["lsblk", "-nd", "-o", "PKNAME", plan["backupDevice"]]).strip()
    require(data_parent and backup_parent and data_parent != backup_parent,
            "backup must be on another physical disk")
    usage = shutil.disk_usage(plan["mountpoint"]).used
    free = shutil.disk_usage(BACKUPS).free
    require(free >= usage + 20 * 1024**3, "insufficient backup capacity and system headroom")
    raw = FSTAB.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == plan["fstabSha256"], "fstab differs from review")
    new = fstab_with_quota(raw, plan["mountpoint"], plan["fstabSource"])
    require(cronjob(plan)["spec"].get("suspend") is False, "backup CronJob is not in reviewed state")
    return mount, raw, new, usage, free


def safe_backup_dir(release):
    root = BACKUPS / "lab-storage-maintenance"
    for directory in reversed(root.parents):
        info = directory.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
                "backup path requires root-protected directories")
    root.mkdir(mode=0o700, exist_ok=True)
    info = root.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o077,
            "backup parent requires private root ownership")
    out = root / release
    out.mkdir(mode=0o700)
    return out


def execute(plan, helper):
    require(os.geteuid() == 0 and os.environ.get("SUDO_USER") == plan["operator"]
            and os.environ.get("SUDO_UID") == str(plan["operatorUid"]), "execute with reviewed operator sudo")
    os.chdir("/")
    fd = os.open("/run/lab-ext4-repair.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        perform(plan, helper)


def perform(plan, helper):
    mount, original, new, _, _ = preflight(plan)
    check_quota_features(plan, enabled=False)
    out = safe_backup_dir(plan["release"])
    (out / "fstab.original").write_bytes(original)
    (out / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    binary = helper.read_bytes()
    require(hashlib.sha256(binary).hexdigest() == plan["helperSha256"], "quota helper checksum changed")
    installed = out / "quota-helper"
    installed.write_bytes(binary)
    installed.chmod(0o700)
    copy = out / "data"
    copy.mkdir(mode=0o700)
    target = plan["mountpoint"]
    source = target + "/"
    backup = str(copy) + "/"
    major_minor = mount["maj:min"]
    paused = False
    online = True
    phase = "preflight"

    def record(value):
        nonlocal phase
        phase = value
        with (out / "progress.log").open("a") as log:
            log.write(value + "\n")
            log.flush()
            os.fsync(log.fileno())
        print(value, flush=True)

    print(f"Backup and recovery record: {out}", flush=True)
    try:
        suspend(plan, False, True)
        paused = True
        record("Waiting for backup tasks to finish")
        drain_backup(plan)
        require_idle(target, major_minor)
        run(["mount", "-o", "remount,ro", target])
        require("ro" in data_mount(plan)["options"].split(","), "backup source is not read-only")
        record("Copying data to the independent NVMe disk")
        run(["rsync", "-aHAXSx", "--numeric-ids", "--info=stats1", "--", source, backup])
        record("Checking all backup file contents and metadata")
        compare_backup(source, backup)
        sample = copy / plan["backupSample"]
        require(sample.resolve().is_relative_to(copy.resolve()) and sample.is_file(), "backup sample missing")
        recovered = out / "sample-restored.cms"
        shutil.copyfile(sample, recovered)
        require(sha(recovered) == plan["backupSampleSha256"], "encrypted backup sample restore mismatch")
        recovered.unlink()
        run(["sync", "-f", out])
        record("Independent backup and sample restore verified")

        require_idle(target, major_minor)
        require(FSTAB.read_bytes() == original, "fstab changed while backing up")
        run(["umount", target])
        online = False
        require(not visible_mounts(major_minor), "data device still mounted")
        device = Path(plan["device"]).stat()
        require(stat.S_ISBLK(device.st_mode) and
                f"{os.major(device.st_rdev)}:{os.minor(device.st_rdev)}" == major_minor,
                "offline device identity changed")
        record("Checking the offline filesystem")
        run(["e2fsck", "-fn", plan["device"]])
        check_quota_features(plan, enabled=False)
        require(not visible_mounts(major_minor), "data device was mounted before conversion")
        record("Enabling the ext4 project quota inode")
        run(["tune2fs", "-O", "project", "-Q", "prjquota", plan["device"]])
        run(["e2fsck", "-fn", plan["device"]])
        check_quota_features(plan, enabled=True)

        record("Mounting the verified device with project quota")
        run(["mount", "-t", "ext4", "-o", "defaults,prjquota", plan["device"], target])
        verified = data_mount(plan)
        require({"rw", "prjquota"} <= set(verified["options"].split(",")), "quota mount flags missing")
        state = json.loads(read([installed, "state", plan["device"]]))
        require(state == {"accounting": True, "enforcement": True}, "kernel project quota not enforcing")
        record("Checking mounted files against the verified copy")
        compare_backup(source, backup)
        atomic_fstab(original, new)
        run(["systemctl", "daemon-reload"])
        record("Persistent mount options verified and kernel quota active")
        suspend(plan, True, False)
        paused = False
        record("COMPLETE: data restored to mount and backup schedule resumed")
    except BaseException:
        print(f"Stopped during: {phase}. Recovery files: {out}", flush=True)
        if paused and online:
            try:
                if "ro" in data_mount(plan)["options"].split(","):
                    run(["mount", "-o", "remount,rw", target])
                require("rw" in data_mount(plan)["options"].split(","), "original mount is not writable")
                suspend(plan, True, False)
                print("Original writable mount and backup schedule restored.", flush=True)
            except (OSError, RuntimeError, subprocess.SubprocessError):
                print("Original state could not be verified. Inspect the mount and backup schedule.", flush=True)
        elif paused:
            print("Backup schedule remains suspended. Inspect progress.log before any retry.", flush=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--helper", required=True, type=Path)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_bytes())
    require(plan["version"] == 1 and re.fullmatch(r"[a-z0-9-]{1,64}", plan["release"]),
            "invalid repair plan version or release")
    target = plan["mountpoint"]
    require(bool(re.fullmatch(r"/[a-zA-Z0-9_-]+", target)), "expected a dedicated data mount")
    for key in ("device", "backupDevice"):
        require(bool(re.fullmatch(r"/dev/[a-zA-Z0-9_-]+", plan[key])), "expected a partition device")
    sample = PurePosixPath(plan["backupSample"])
    require(not sample.is_absolute() and ".." not in sample.parts and sample.suffix == ".cms",
            "invalid backup sample path")
    require(pwd.getpwnam(plan["operator"]).pw_uid == plan["operatorUid"], "operator identity changed")
    helper = args.helper.resolve(strict=True)
    require(sha(helper) == plan["helperSha256"], "quota helper checksum mismatch")
    if args.execute:
        execute(plan, helper)
    else:
        _, _, _, usage, free = preflight(plan)
        print(json.dumps({"reviewPassed": True, "sourceUsedBytes": usage,
                          "backupAvailableBytes": free, "diskChanged": False}))


if __name__ == "__main__":
    main()

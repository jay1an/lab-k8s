"""cpu-v1 rootless SSH startup. No Kubernetes calls or personal-data lifecycle I/O."""
import base64
import binascii
import os
from pathlib import Path
import platform
import re
import stat
import struct
import subprocess
import sys
import tempfile

HOME = Path("/home/dev")
RUNTIME_ROOT = Path("/run/lab-workspace")
KEY_INPUT = Path("/etc/lab-workspace/authorized-keys/authorized_keys")
HOSTKEY_INPUT = Path("/etc/lab-workspace/hostkeys/ssh_host_ed25519_key")
TEMPLATE = Path("/usr/local/share/lab-workspace/sshd_config.in")
NSS_LIBRARY = "/usr/local/lib/libnss_wrapper.so"


class ContractError(Exception):
    pass


def number(value, name, minimum, maximum):
    if not re.fullmatch(r"[1-9][0-9]{0,9}", value or ""):
        raise ContractError(f"{name} must be a canonical decimal integer")
    result = int(value)
    if not minimum <= result <= maximum:
        raise ContractError(f"{name} is outside the permitted range")
    return result


def identity(environment, uid, gid, groups):
    expected_uid = number(environment.get("LAB_WORKSPACE_UID"), "LAB_WORKSPACE_UID", 10000, 2147483647)
    expected_gid = number(environment.get("LAB_WORKSPACE_GID"), "LAB_WORKSPACE_GID", 10000, 2147483647)
    if 65534 in (expected_uid, expected_gid):
        raise ContractError("anonymous/nobody POSIX IDs are reserved")
    if (uid, gid) != (expected_uid, expected_gid) or set(groups) - {gid}:
        raise ContractError("effective UID/GID/groups do not match the platform identity")
    port = number(environment.get("LAB_SSH_PORT", "2222"), "LAB_SSH_PORT", 1024, 65535)
    return expected_uid, expected_gid, port


def mounted_at(path, mountinfo):
    # mountinfo uses octal escapes for whitespace/backslashes in mount points.
    def unescape(value):
        return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), value)
    return any(len(fields) > 4 and unescape(fields[4]) == str(path)
               for fields in (line.split() for line in mountinfo.splitlines()))


def private_directory(path, uid, gid, home=False):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or (info.st_uid, info.st_gid) != (uid, gid):
        raise ContractError("directory must be a real directory owned by the platform UID/GID")
    mode = stat.S_IMODE(info.st_mode)
    # Home may retain fsGroup/SGID permissions for the owner's unique group.
    valid_mode = mode & 0o707 == 0o700 if home else mode == 0o700
    if not valid_mode or not os.access(path, os.W_OK | os.X_OK):
        raise ContractError("directory must be private to the owner and writable/searchable")


def public_keys(text):
    keys = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2 or parts[0] != "ssh-ed25519":
            raise ContractError("only plain Ed25519 public keys are accepted; key options are forbidden")
        try:
            blob = base64.b64decode(parts[1], validate=True)
        except (ValueError, binascii.Error) as error:
            raise ContractError("invalid Ed25519 public key encoding") from error
        expected_prefix = struct.pack(">I", 11) + b"ssh-ed25519" + struct.pack(">I", 32)
        if len(blob) != 51 or not blob.startswith(expected_prefix):
            raise ContractError("invalid Ed25519 public key structure")
        keys.append("ssh-ed25519 " + parts[1])
    if not keys:
        raise ContractError("at least one registered Ed25519 public key is required")
    return "\n".join(dict.fromkeys(keys)) + "\n"


def nss_files(passwd, group, uid, gid):
    for rows, name, identifier in [(passwd, "passwd", uid), (group, "group", gid)]:
        for line in rows.splitlines():
            fields = line.split(":")
            if len(fields) >= 3 and (fields[0] == "dev" or fields[2] == str(identifier)):
                raise ContractError(f"platform identity collides with an image {name} entry")
    return (passwd.rstrip() + f"\ndev:x:{uid}:{gid}:Workspace:/home/dev:/usr/local/bin/lab-workspace-shell\n",
            group.rstrip() + f"\ndev:x:{gid}:\n")


def protected_input_file(path, uid, gid, secret=False):
    info = path.stat()  # Kubernetes projected Secret symlinks are intentional.
    if not stat.S_ISREG(info.st_mode) or info.st_uid not in (0, uid) or info.st_mode & 0o022:
        raise ContractError("SSH source must be root/owner-owned and not group/world writable")
    if secret and (info.st_mode & 0o007 or (info.st_mode & 0o040 and info.st_gid != gid)):
        raise ContractError("HostKey must not be readable outside the owner's group")


def atomic_private_file(path, data):
    # Replacing a name does not follow a pre-existing symlink. The parent is private.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".prepare-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def render_config(template, runtime, port, authorized_keys):
    # Paths here are internal constants or test-owned paths, never request values.
    if any(character in str(path) for path in (runtime, authorized_keys) for character in '\n\r"\\ '):
        raise ContractError("input paths cannot contain SSH config metacharacters")
    return template.format(runtime=runtime, port=port, authorized_keys=authorized_keys)


def nss_environment(runtime):
    return dict(os.environ, LD_PRELOAD=NSS_LIBRARY,
                NSS_WRAPPER_PASSWD=str(runtime / "passwd"),
                NSS_WRAPPER_GROUP=str(runtime / "group"))


def runtime_directory(path, uid, gid):
    path.mkdir(mode=0o700, exist_ok=True)
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(descriptor)
        if (info.st_uid, info.st_gid) != (uid, gid) or stat.S_IMODE(info.st_mode) not in (0o700, 0o2700):
            raise ContractError("runtime directory must be private and owned by the platform identity")
        # fsGroup emptyDir parents can be SGID; new subdirectories inherit it.
        # Only normalize our runtime directory, never the personal home or PVC.
        os.fchmod(descriptor, 0o700)
    finally:
        os.close(descriptor)
    private_directory(path, uid, gid)


def stage_inputs(runtime, uid, gid, key_input, hostkey_input, passwd, group, template, port):
    runtime_directory(runtime, uid, gid)
    # Projected Kubernetes Secrets use symlinks; source volumes must be read-only.
    protected_input_file(key_input, uid, gid)
    public_keys(key_input.read_text(encoding="utf-8"))
    protected_input_file(hostkey_input, uid, gid, secret=True)
    passwd_text, group_text = nss_files(passwd, group, uid, gid)
    atomic_private_file(runtime / "passwd", passwd_text.encode())
    atomic_private_file(runtime / "group", group_text.encode())
    atomic_private_file(runtime / "ssh_host_ed25519_key", hostkey_input.read_bytes())
    try:
        result = subprocess.run(
            ["ssh-keygen", "-y", "-P", "", "-f", str(runtime / "ssh_host_ed25519_key")],
            check=True, capture_output=True, text=True, timeout=10, env=nss_environment(runtime),
        )
        public_keys(result.stdout)
    except (subprocess.SubprocessError, OSError) as error:
        raise ContractError("a valid unencrypted Ed25519 HostKey must be provided by the platform") from error
    atomic_private_file(runtime / "sshd_config", render_config(template, runtime, port, key_input).encode())


def main():
    if sys.argv[1:] not in ([], ["--check"]):
        raise ContractError("usage: lab-workspace [--check]")
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise ContractError("cpu-v1 requires Linux amd64")
    uid, gid, port = identity(os.environ, os.geteuid(), os.getegid(), os.getgroups())
    mounts = Path("/proc/self/mountinfo").read_text()
    if not mounted_at(HOME, mounts) or not mounted_at(RUNTIME_ROOT, mounts):
        raise ContractError("personal home and runtime emptyDir must be explicitly mounted")
    private_directory(HOME, uid, gid, home=True)
    os.umask(0o077)
    if not Path(NSS_LIBRARY).is_file():
        raise ContractError("NSS wrapper library is missing")
    runtime = RUNTIME_ROOT / "runtime"
    stage_inputs(runtime, uid, gid, KEY_INPUT, HOSTKEY_INPUT,
                 Path("/etc/passwd").read_text(), Path("/etc/group").read_text(), TEMPLATE.read_text(), port)
    environment = dict(nss_environment(runtime), HOME=str(HOME), USER="dev", LOGNAME="dev")
    config = str(runtime / "sshd_config")
    # Suppress diagnostics that could contain malformed secret input.
    try:
        subprocess.run(["/usr/sbin/sshd", "-t", "-f", config], env=environment,
                       check=True, capture_output=True, timeout=10)
    except subprocess.SubprocessError as error:
        raise ContractError("sshd input/config validation failed") from error
    if sys.argv[1:] == ["--check"]:
        print("cpu-v1 inputs and sshd configuration validated; no SSH login tested")
        return
    os.chdir(HOME)
    os.execve("/usr/sbin/sshd", ["/usr/sbin/sshd", "-D", "-e", "-f", config], environment)


if __name__ == "__main__":
    try:
        main()
    except ContractError as error:
        # ContractError messages contain field names/rules, never input material.
        print(f"workspace startup rejected: {error}", file=sys.stderr)
        sys.exit(1)
    except (OSError, UnicodeError):
        print("workspace startup rejected: cannot safely read/write required files", file=sys.stderr)
        sys.exit(1)

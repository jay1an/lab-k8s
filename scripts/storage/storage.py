"""Version 1 storage contract and conservative, fd-relative administrator preparation."""
import contextlib
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import uuid

MANAGER = "lab-storage-v1"


def strict_json(value):
    def pairs(items):
        result = {}
        for key, item in items:
            if key in result:
                raise ValueError("duplicate JSON field")
            result[key] = item
        return result

    def constant(_):
        raise ValueError("nonfinite JSON value")
    return json.loads(value, object_pairs_hook=pairs, parse_constant=constant)


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("numeric value outside contract")
    return value


def absolute(value):
    if not isinstance(value, str) or len(value) > 512 or not re.fullmatch(r"/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+", value):
        raise ValueError("expected canonical absolute path without escapes or whitespace")
    return value


def user(value):
    if set(value) != {"id", "uid", "project_id", "quota_mib", "inode_limit"}:
        raise ValueError("unknown or missing user fields")
    identifier = uuid.UUID(value["id"])
    if str(identifier) != value["id"] or identifier.int == 0:
        raise ValueError("user ID must be a nonzero canonical UUID")
    integer(value["uid"], 10000, 2147483647)
    if value["uid"] == 65534:
        raise ValueError("anonymous UID/GID is reserved")
    integer(value["project_id"], 100000, 2147483647)
    integer(value["quota_mib"], 1, 1048576)  # first-phase ceiling: 1 TiB per home
    integer(value["inode_limit"], 128, 2147483647)
    return dict(value)


def bindings(values):
    if not isinstance(values, list) or not values or len(values) > 10000:
        raise ValueError("nonempty bounded user list required")
    result = [user(v) for v in values]
    for key in ("id", "uid", "project_id"):
        if len({u[key] for u in result}) != len(result):
            raise ValueError("duplicate user, POSIX or project binding")
    return sorted(result, key=lambda u: u["id"])


def config(value):
    required = {"version", "purpose", "mountpoint", "filesystem_uuid", "storage_root", "nfs_server", "allowed_networks", "public_capacity_mib", "users"}
    if set(value) != required or type(value["version"]) is not int or value["version"] != 1:
        raise ValueError("unsupported storage configuration")
    if value["purpose"] not in ("production", "acceptance"):
        raise ValueError("unknown purpose")
    result = dict(value)
    mount, root = absolute(value["mountpoint"]), absolute(value["storage_root"])
    if not root.startswith(mount + "/"):
        raise ValueError("dedicated storage root must be below the filesystem mount")
    filesystem = uuid.UUID(value["filesystem_uuid"])
    if str(filesystem) != value["filesystem_uuid"] or filesystem.int == 0:
        raise ValueError("filesystem UUID required")
    server = value["nfs_server"]
    if not isinstance(server, str) or len(server) > 253 or not re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", server):
        raise ValueError("canonical IPv4 or DNS NFS server required")
    if re.fullmatch(r"[0-9.]+", server):
        ipaddress.IPv4Address(server)
    if not isinstance(value["allowed_networks"], list) or not 1 <= len(value["allowed_networks"]) <= 32:
        raise ValueError("bounded NFS client list required")
    networks = [ipaddress.ip_network(n, strict=True) for n in value["allowed_networks"]]
    if any(n.version != 4 or n.prefixlen < 24 for n in networks):
        raise ValueError("use narrow IPv4 compute-node ranges, preferably /32")
    for i, n in enumerate(networks):
        if any(n.overlaps(other) for other in networks[:i]):
            raise ValueError("duplicate/overlapping client ranges")
    result["allowed_networks"] = [str(n) for n in networks]
    integer(value["public_capacity_mib"], 1, 1073741824)
    result["users"] = bindings(value["users"])
    return result


def identity(c):
    return {key: c[key] for key in ("filesystem_uuid", "storage_root", "purpose")}


def reconcile(c, registry):
    if set(registry) != {"version", "identity", "bindings"} or type(registry["version"]) is not int or registry["version"] != 1 or registry["identity"] != identity(c):
        raise ValueError("storage registry identity/version differs")
    previous = {u["id"]: u for u in bindings(registry["bindings"])} if registry["bindings"] else {}
    desired = {u["id"]: u for u in c["users"]}
    if not previous.keys() <= desired.keys():
        raise ValueError("removal/reuse of persistent bindings is not supported")
    for key, old in previous.items():
        new = desired[key]
        if any(old[k] != new[k] for k in ("uid", "project_id")):
            raise ValueError("immutable owner/POSIX/project binding changed")
        if new["quota_mib"] < old["quota_mib"] or new["inode_limit"] < old["inode_limit"]:
            raise ValueError("shrinking limits requires a separate data/usage review")
    return {"version": 1, "identity": identity(c), "bindings": c["users"]}, previous


def run(argv, **kwargs):
    return subprocess.run(argv, check=True, capture_output=True,
        env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}, **kwargs).stdout


class LinuxQuota:
    def __init__(self, helper, device):
        self.helper, self.device = str(helper), device

    def call(self, *args, fd=None):
        return json.loads(run([self.helper, *map(str, args)], pass_fds=() if fd is None else (fd,)))

    def state(self):
        return self.call("state", self.device)

    def quota(self, project):
        return self.call("get", self.device, project)

    def limit(self, u):
        return self.call("limit", self.device, u["project_id"], u["quota_mib"] * 1024, u["inode_limit"])

    def project(self, fd):
        return self.call("inspect-fd", fd, fd=fd)

    def assign(self, fd, project):
        return self.call("assign-fd", fd, project, fd=fd)

    def owner(self, fd):
        st = os.fstat(fd)
        return st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode)

    def publish(self, fd, uid):
        os.fchown(fd, uid, uid)
        os.fchmod(fd, 0o700)


def check_quota(q, u):
    return (q["blocks"] == q["softBlocks"] == u["quota_mib"] * 1024
        and q["inodes"] == q["softInodes"] == u["inode_limit"])


class Tree:
    """Only root-controlled ancestors; all mutations use held directory FDs."""
    def __init__(self, trusted_uid=0):
        self.uid = trusted_uid

    def trusted(self, fd):
        st = os.fstat(fd)
        if st.st_uid != self.uid or stat.S_IMODE(st.st_mode) & 0o022:
            raise ValueError("directory is not protected by its trusted administrator")

    @contextlib.contextmanager
    def child(self, parent, name, mode=None, trusted=True):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name in (".", ".."):
            raise ValueError("invalid single path component")
        if mode is not None:
            created = False
            try:
                os.mkdir(name, mode, dir_fd=parent)
                created = True
            except FileExistsError:
                pass
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            if mode is not None and created:
                os.fchmod(fd, mode)
            if trusted:
                self.trusted(fd)
            if mode is not None and trusted and stat.S_IMODE(os.fstat(fd).st_mode) != mode:
                raise ValueError("existing administrator directory mode differs")
            yield fd
        finally:
            os.close(fd)

    @contextlib.contextmanager
    def root(self, path):
        with contextlib.ExitStack() as stack:
            fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
            stack.callback(os.close, fd)
            for name in Path(path).parts[1:-1]:
                fd = stack.enter_context(self.child(fd, name))
            fd = stack.enter_context(self.child(fd, Path(path).name, 0o755))
            yield fd

    def load(self, control):
        try:
            fd = os.open("registry.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=control)
        except FileNotFoundError:
            return None
        with os.fdopen(fd) as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid != self.uid or st.st_nlink != 1 or stat.S_IMODE(st.st_mode) != 0o600:
                raise ValueError("untrusted registry")
            return strict_json(stream.read())

    def save(self, control, value):
        name = ".registry-" + secrets.token_hex(12)
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=control)
        try:
            with os.fdopen(fd, "w") as stream:
                json.dump(value, stream, sort_keys=True); stream.write("\n"); stream.flush(); os.fsync(stream.fileno())
            os.replace(name, "registry.json", src_dir_fd=control, dst_dir_fd=control)
            os.fsync(control)
        finally:
            try:
                os.unlink(name, dir_fd=control)
            except FileNotFoundError:
                pass


def prepare(c, backend, tree=None):
    c = config(c)
    tree = tree or Tree()
    state = backend.state()
    if state != {"accounting": True, "enforcement": True}:
        raise ValueError("project quota accounting AND enforcement must already be active")
    with tree.root(c["storage_root"]) as root, tree.child(root, ".control", 0o700) as control:
        if os.fstat(control).st_dev != os.fstat(root).st_dev or backend.project(root)["projectID"] != 0:
            raise ValueError("control/root must belong to the dedicated, unassigned filesystem tree")
        lock = os.open("lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600, dir_fd=control)
        try:
            st = os.fstat(lock)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != tree.uid or st.st_nlink != 1 or stat.S_IMODE(st.st_mode) != 0o600:
                raise ValueError("untrusted lock")
            fcntl.flock(lock, fcntl.LOCK_EX)
            old = tree.load(control)
            if old is None:
                if set(os.listdir(root)) != {".control"} or set(os.listdir(control)) != {"lock"}:
                    raise ValueError("refusing to adopt unknown storage data")
                old = {"version": 1, "identity": identity(c), "bindings": []}
            new, previous = reconcile(c, old)
            for u in c["users"]:
                if u["id"] not in previous and any(backend.quota(u["project_id"]).values()):
                    raise ValueError("new project ID is already used on this filesystem")
            # Reserve identities durably before user directories/project flags. Interrupted
            # preparation can resume; mappings are never removed or reassigned.
            tree.save(control, new)
            with tree.child(root, "users", 0o711) as users:
                for u in c["users"]:
                    key = uuid.UUID(u["id"]).hex
                    with tree.child(users, key, 0o711) as owner:
                        try:
                            os.mkdir("home", 0o700, dir_fd=owner)
                        except FileExistsError:
                            pass
                        with tree.child(owner, "home", trusted=False) as home:
                            if os.fstat(home).st_dev != os.fstat(root).st_dev:
                                raise ValueError("home crosses into another filesystem")
                            pid = backend.project(home)
                            own = backend.owner(home)
                            if pid["projectID"] == 0 and not os.listdir(home) and own[0] == tree.uid:
                                backend.assign(home, u["project_id"])
                            elif pid != {"projectID": u["project_id"], "inherit": True}:
                                raise ValueError("home has an unexpected project or lacks inheritance")
                            if backend.project(home) != {"projectID": u["project_id"], "inherit": True}:
                                raise ValueError("project binding did not persist")
                            own = backend.owner(home)
                            if own not in ((tree.uid, os.getegid(), 0o700), (u["uid"], u["uid"], 0o700)):
                                raise ValueError("home owner/mode mismatch; never recursively repair user data")
                            q = backend.quota(u["project_id"])
                            if q["blocks"] > u["quota_mib"] * 1024 or q["inodes"] > u["inode_limit"]:
                                raise ValueError("refusing to lower a live hard limit")
                            if q["bytesUsed"] > u["quota_mib"] * 1048576 or q["inodesUsed"] > u["inode_limit"]:
                                raise ValueError("existing usage exceeds requested limits")
                            backend.limit(u)
                            if not check_quota(backend.quota(u["project_id"]), u):
                                raise ValueError("hard limits did not persist")
                            if own[0] == tree.uid:
                                if os.listdir(home):
                                    raise ValueError("unpublished home is no longer empty")
                                backend.publish(home, u["uid"])
                            if backend.owner(home) != (u["uid"], u["uid"], 0o700):
                                raise ValueError("published ownership mismatch")
                            if backend.project(home) != {"projectID": u["project_id"], "inherit": True}:
                                raise ValueError("project binding did not persist")
            with tree.child(root, "public", 0o755) as public:
                for name in ("datasets", "models"):
                    with tree.child(public, name, 0o755) as shared:
                        if os.fstat(shared).st_dev != os.fstat(root).st_dev:
                            raise ValueError("public directory crosses into another filesystem")
                        if c["purpose"] == "acceptance":
                            try:
                                os.mkdir("acceptance-probe", 0o777, dir_fd=shared)
                                # Test-only empty leaf: let the server export RO, rather
                                # than Unix DAC, be the reason writes fail over NFS.
                                fd = os.open("acceptance-probe", os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=shared)
                                try: os.fchmod(fd, 0o777)
                                finally: os.close(fd)
                            except FileExistsError:
                                with tree.child(shared, "acceptance-probe", trusted=False) as probe:
                                    if os.fstat(probe).st_uid != tree.uid or stat.S_IMODE(os.fstat(probe).st_mode) != 0o777:
                                        raise ValueError("unexpected acceptance probe ownership/mode")
            return new
        finally:
            os.close(lock)

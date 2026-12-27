"""Test doubles: real temporary directories with fake kernel quota and fake API objects."""
import contextlib
import copy
import os
from pathlib import Path
import stat
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "services" / "lab-storage"))
sys.path.insert(0, str(ROOT / "scripts" / "storage"))

from lab_storage import kube, model  # noqa: E402
import storage  # noqa: E402


class LocalTree(storage.Tree):
    """Anchor the fd-relative tree at a private temporary directory."""

    def __init__(self, uid=None):
        super().__init__(os.getuid() if uid is None else uid)

    @contextlib.contextmanager
    def root(self, path):
        Path(path).mkdir(mode=0o755, exist_ok=True)
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            self.trusted(fd)
            yield fd
        finally:
            os.close(fd)


class FakeQuota(storage.LinuxQuota):
    def __init__(self):
        self.projects, self.owners, self.quotas = {}, {}, {}
        self.enforced, self.fail_limit, self.assign_works = True, False, True
        self.published = []

    def state(self):
        return {"accounting": True, "enforcement": self.enforced}

    def quota(self, pid):
        return self.quotas.setdefault(pid, dict.fromkeys(
            ("blocks", "softBlocks", "inodes", "softInodes", "bytesUsed", "inodesUsed"), 0)).copy()

    def limit(self, u):
        if self.fail_limit:
            raise RuntimeError("injected kernel quota failure")
        q = self.quota(u["project_id"])
        q.update({"blocks": u["quota_mib"] * 1024, "softBlocks": u["quota_mib"] * 1024,
                  "inodes": u["inode_limit"], "softInodes": u["inode_limit"]})
        self.quotas[u["project_id"]] = q

    def project(self, fd):
        return self.projects.get(os.fstat(fd).st_ino, {"projectID": 0, "inherit": False})

    def assign(self, fd, project):
        if self.assign_works:
            self.projects[os.fstat(fd).st_ino] = {"projectID": project, "inherit": True}

    def owner(self, fd):
        st = os.fstat(fd)
        return (*self.owners.get(st.st_ino, (st.st_uid, st.st_gid)), stat.S_IMODE(st.st_mode))

    def publish(self, fd, uid):
        self.owners[os.fstat(fd).st_ino] = (uid, uid)
        os.fchmod(fd, 0o700)
        self.published.append(uid)


class FakeKube(kube.Kubectl):
    """In-memory API objects; inherits create-or-verify semantics."""

    def __init__(self):
        super().__init__("kubectl", "/dev/null")
        self.objects, self.namespaces = {}, {}
        self.fail_create = set()
        self.creates = []

    def delete(self, kind, name, namespace=None):
        key = (kind.lower(), name, namespace if kind != "PersistentVolume" else None)
        self.objects.pop(key, None)

    def get(self, kind, name, namespace=None):
        return copy.deepcopy(self.objects.get((kind.lower(), name, namespace)))

    def create(self, manifest):
        kind = manifest["kind"]
        if kind in self.fail_create:
            raise kube.KubeError("injected create failure for " + kind)
        namespace = manifest["metadata"].get("namespace")
        value = copy.deepcopy(manifest)
        if kind == "PersistentVolumeClaim":
            value.setdefault("status", {})["phase"] = "Bound"
            value["status"]["capacity"] = dict(manifest["spec"]["resources"]["requests"])
        self.objects[(kind.lower(), manifest["metadata"]["name"], namespace)] = value
        self.creates.append((kind, manifest["metadata"]["name"]))
        return value

    def object(self, kind, name, namespace=None):
        return self.objects.get((kind.lower(), name, namespace))

    def pods_using_claim(self, namespace, claim):
        found = []
        for (kind, name, ns), value in self.objects.items():
            if kind != "pod" or ns != namespace:
                continue
            volumes = (value.get("spec") or {}).get("volumes") or []
            if any(((v.get("persistentVolumeClaim") or {}).get("claimName")) == claim for v in volumes):
                found.append(name)
        return sorted(found)

    def namespace_owner(self, namespace):
        if namespace not in self.namespaces:
            raise kube.KubeError("user namespace does not exist yet")
        return self.namespaces[namespace]

    def wait_claim_bound(self, namespace, claim, capacity, timeout, sleep=None, volume=None):
        current = self.get("persistentvolumeclaim", claim, namespace)
        if current is None or current.get("status", {}).get("phase") != "Bound":
            raise kube.KubeError("claim did not become Bound before the timeout")
        if volume is not None and current.get("spec", {}).get("volumeName") != volume:
            raise kube.KubeError("claim is bound to another volume")
        if kube.quantity_bytes(capacity) != kube.quantity_bytes(
                current.get("status", {}).get("capacity", {}).get("storage")):
            raise kube.KubeError("claim has a different capacity")
        return current


def executor_directory():
    """Give each mock executor a private Unix socket with a short, canonical path.

    The real validator caps socket names at 100 bytes. An inherited TMPDIR can
    already be longer, or contain characters forbidden in executor paths.
    """
    return tempfile.TemporaryDirectory(prefix="lab-executor-", dir="/tmp")


def platform_config(tmp, **overrides):
    tmp = Path(tmp)
    state = tmp / "state"
    state.mkdir(mode=0o700, exist_ok=True)
    run = tmp / "run"
    run.mkdir(mode=0o700, exist_ok=True)
    value = {
        "version": 1,
        "storage": {
            "version": 1, "purpose": "production", "mountpoint": str(tmp),
            "filesystem_uuid": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "storage_root": str(tmp / "storage"), "nfs_server": "10.0.0.179",
            "allowed_networks": ["10.0.0.213/32"], "public_capacity_mib": 1024,
        },
        "stateDir": str(state), "kubectl": "/usr/bin/kubectl", "kubeconfig": str(tmp / "kubeconfig"),
        "helper": str(tmp / "quota-helper"), "device": "/dev/sda1",
        "socket": str(run / "executor.sock"), "tokenFile": str(run / "token"),
        "allowedPeerUids": [os.getuid()], "defaultInodeLimit": 1024, "minimumQuotaMib": 32,
        "timeoutSeconds": 30, "trustedUid": os.getuid(), "applyPublicClaims": False,
        "nfsExport": {"enabled": False, "exportsFile": str(tmp / "exports.d" / "lab-storage.exports")},
        "runner": {"endpoint": "http://127.0.0.1:9", "tokenFile": str(run / "runner-token"),
                   "runnerId": "lab-storage-test", "pollSeconds": 2, "leaseSeconds": 30, "caFile": None},
    }
    value.update(overrides)
    return value


USER = "585608ca-cffb-4ccd-a426-cec3c4d5dd6e"
USER2 = "11111111-1111-4111-8111-111111111111"

"""Minimal Kubernetes client: create-or-verify only.

There is deliberately no generic apply/exec/patch surface. The executor can
create the PV/PVC pair rendered by the reviewed storage tooling, verify that an
object it already owns still matches the desired binding, and read namespace
ownership. Anything else is out of scope for a storage service.
"""
import json
import shutil
import subprocess
import time

OWNER = "resources.lab.internal/user-id"
MANAGER = "lab-storage-v1"


class KubeError(RuntimeError):
    pass


class Conflict(KubeError):
    """An existing object or namespace contradicts the trusted binding."""


def _dig(manifest, *path, default=None):
    value = manifest
    for key in path:
        if not isinstance(value, dict):
            return default
        value = value.get(key)
        if value is None:
            return default
    return value


def verify_volume(existing, desired):
    """Compare the immutable parts of an object the executor created earlier."""
    kind = desired["kind"]
    for key in ("managed-by", "user-id"):
        label = "app.kubernetes.io/managed-by" if key == "managed-by" else OWNER
        if _dig(existing, "metadata", "labels", label) != _dig(desired, "metadata", "labels", label):
            raise Conflict("%s %s is not owned by the expected binding" % (kind, desired["metadata"]["name"]))
    if kind == "PersistentVolume":
        checks = [
            (("spec", "capacity", "storage"), "capacity"),
            (("spec", "persistentVolumeReclaimPolicy"), "reclaim policy"),
            (("spec", "csi", "volumeHandle"), "volume handle"),
            (("spec", "claimRef"), "claim reference"),
        ]
    else:
        checks = [
            (("spec", "volumeName"), "volume name"),
            (("spec", "resources", "requests", "storage"), "requested capacity"),
        ]
    for path, label in checks:
        if _dig(existing, *path) != _dig(desired, *path):
            raise Conflict("%s %s has a mismatched %s" % (kind, desired["metadata"]["name"], label))
    if kind == "PersistentVolume" and _dig(existing, "spec", "csi", "readOnly") != _dig(desired, "spec", "csi", "readOnly"):
        raise Conflict("PersistentVolume %s has a mismatched access mode" % desired["metadata"]["name"])


class Kubectl:
    def __init__(self, binary, kubeconfig, timeout=30):
        self.binary = binary
        self.kubeconfig = kubeconfig
        self.timeout = timeout

    def _run(self, args, stdin=None, timeout=None):
        argv = [self.binary, "--kubeconfig", self.kubeconfig, *args]
        try:
            done = subprocess.run(argv, input=stdin, capture_output=True, text=True,
                                  timeout=timeout or self.timeout,
                                  env={"PATH": "/usr/local/bin:/usr/bin:/bin", "LC_ALL": "C"})
        except (OSError, subprocess.TimeoutExpired) as error:
            raise KubeError("kubectl invocation failed: %s" % type(error).__name__) from None
        if done.returncode:
            message = (done.stderr or done.stdout or "").strip().splitlines()
            raise KubeError("kubectl rejected the request: " + (" ".join(message[-2:])[:400] or "unknown error"))
        return done.stdout

    def get(self, kind, name, namespace=None):
        args = ["get", kind, name, "-o", "json"]
        if namespace:
            args[3:3] = ["-n", namespace]
        try:
            return json.loads(self._run(args))
        except KubeError as error:
            if "NotFound" in str(error) or "not found" in str(error).lower():
                return None
            raise

    def create(self, manifest):
        return json.loads(self._run(["create", "-f", "-"], stdin=json.dumps(manifest)))

    def namespace_owner(self, namespace):
        namespace = self.get("namespace", namespace)
        if namespace is None:
            raise KubeError("user namespace does not exist yet")
        return _dig(namespace, "metadata", "labels", OWNER)

    def ensure(self, manifest, namespace=None):
        kind = manifest["kind"]
        name = manifest["metadata"]["name"]
        existing = self.get(kind, name, namespace if kind != "PersistentVolume" else None)
        if existing is None:
            return self.create(manifest)
        verify_volume(existing, manifest)
        return existing

    def wait_claim_bound(self, namespace, claim, capacity, timeout, sleep=time.sleep):
        deadline = time.monotonic() + timeout
        while True:
            current = self.get("persistentvolumeclaim", claim, namespace)
            if current is not None:
                phase = _dig(current, "status", "phase")
                bound = _dig(current, "status", "capacity", "storage")
                if phase == "Bound" and bound == capacity:
                    return current
                if phase == "Lost":
                    raise KubeError("claim lost its volume")
            if time.monotonic() >= deadline:
                raise KubeError("claim did not become Bound before the timeout")
            sleep(2)


def require_kubectl(binary):
    if not shutil.which(binary):
        raise KubeError("kubectl is not available at the configured path")

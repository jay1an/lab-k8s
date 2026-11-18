"""Minimal Kubernetes client: create-or-verify only.

There is deliberately no generic apply/exec/patch surface. The executor can
create the PV/PVC pair rendered by the reviewed storage tooling, verify that an
object it already owns still matches the desired binding, and read namespace
ownership. Anything else is out of scope for a storage service.

Idempotency is defined against *real* API objects, not a simplified fake:
Kubernetes adds ``claimRef.uid``/``resourceVersion`` after binding, normalises
quantities (``1Gi`` == ``1024Mi``), and server-defaults fields. Verification
therefore compares only trusted identity fields and normalised values.
"""
from decimal import Decimal, InvalidOperation
import json
import re
import shutil
import subprocess
import time

OWNER = "lab.example/owner-id"
MANAGED = "app.kubernetes.io/managed-by"
MANAGER = "lab-storage-v1"

_UNITS = {
    "": 1, "Ki": 1024, "Mi": 1024 ** 2, "Gi": 1024 ** 3, "Ti": 1024 ** 4, "Pi": 1024 ** 5, "Ei": 1024 ** 6,
    "k": 1000, "M": 1000 ** 2, "G": 1000 ** 3, "T": 1000 ** 4, "P": 1000 ** 5, "E": 1000 ** 6,
}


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


def quantity_bytes(value):
    """Kubernetes Quantity -> bytes, so 1Gi and 1024Mi compare equal."""
    if isinstance(value, bool) or value is None:
        raise ValueError("invalid quantity")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    text = str(value).strip()
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([A-Za-z]*)", text)
    if not match or (match.group(2) not in _UNITS and match.group(2) != "m"):
        raise ValueError("unsupported quantity: " + text[:32])
    number, suffix = Decimal(match.group(1)), match.group(2)
    if suffix == "m":
        return int(number / 1000)
    try:
        return int(number * _UNITS[suffix])
    except InvalidOperation:
        raise ValueError("invalid quantity") from None


def _modes(value):
    return sorted(str(item) for item in (value or []))


def _class(value):
    return value or ""


def verify_volume(existing, desired):
    """Compare the immutable parts of an object the executor created earlier.

    A bound PV carries a server-added ``claimRef.uid``/``resourceVersion``; only
    namespace/name are ours, the rest is accepted as-is. Access modes and
    quantities are compared semantically, not as strings.
    """
    kind = desired["kind"]
    name = desired["metadata"]["name"]
    for label in (MANAGED, OWNER):
        if _dig(existing, "metadata", "labels", label) != _dig(desired, "metadata", "labels", label):
            raise Conflict("%s %s is not owned by the expected binding" % (kind, name))
    if _modes(_dig(existing, "spec", "accessModes")) != _modes(_dig(desired, "spec", "accessModes")):
        raise Conflict("%s %s has different access modes" % (kind, name))
    if _class(_dig(existing, "spec", "storageClassName")) != _class(_dig(desired, "spec", "storageClassName")):
        raise Conflict("%s %s uses a different StorageClass" % (kind, name))
    if _dig(existing, "spec", "volumeMode", default="Filesystem") != _dig(desired, "spec", "volumeMode", default="Filesystem"):
        raise Conflict("%s %s has a different volume mode" % (kind, name))
    if kind == "PersistentVolume":
        _verify_pv(existing, desired, name)
    else:
        _verify_pvc(existing, desired, name)


def _verify_pv(existing, desired, name):
    try:
        capacity = quantity_bytes(_dig(existing, "spec", "capacity", "storage"))
        expected = quantity_bytes(_dig(desired, "spec", "capacity", "storage"))
    except ValueError:
        raise Conflict("PersistentVolume %s has an unreadable capacity" % name) from None
    if capacity != expected:
        raise Conflict("PersistentVolume %s has a mismatched capacity" % name)
    if _dig(existing, "spec", "persistentVolumeReclaimPolicy") != "Retain":
        raise Conflict("PersistentVolume %s is not Retain" % name)
    if _dig(existing, "spec", "csi", "volumeHandle") != _dig(desired, "spec", "csi", "volumeHandle"):
        raise Conflict("PersistentVolume %s has a mismatched volume handle" % name)
    for attribute in ("server", "share"):
        if (_dig(existing, "spec", "csi", "volumeAttributes", attribute)
                != _dig(desired, "spec", "csi", "volumeAttributes", attribute)):
            raise Conflict("PersistentVolume %s has a mismatched %s" % (name, attribute))
    if bool(_dig(existing, "spec", "csi", "readOnly")) != bool(_dig(desired, "spec", "csi", "readOnly")):
        raise Conflict("PersistentVolume %s has a mismatched read-only flag" % name)
    claim = _dig(existing, "spec", "claimRef", default={})
    wanted = _dig(desired, "spec", "claimRef", default={})
    if (claim.get("namespace"), claim.get("name")) != (wanted.get("namespace"), wanted.get("name")):
        raise Conflict("PersistentVolume %s is bound to another claim" % name)


def _verify_pvc(existing, desired, name):
    if _dig(existing, "spec", "volumeName") != _dig(desired, "spec", "volumeName"):
        raise Conflict("PersistentVolumeClaim %s is bound to another volume" % name)
    try:
        requested = quantity_bytes(_dig(existing, "spec", "resources", "requests", "storage"))
        expected = quantity_bytes(_dig(desired, "spec", "resources", "requests", "storage"))
    except ValueError:
        raise Conflict("PersistentVolumeClaim %s has an unreadable request" % name) from None
    if requested != expected:
        raise Conflict("PersistentVolumeClaim %s requests a different capacity" % name)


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
        return json.loads(self._run(["create", "-f", "-", "-o", "json"], stdin=json.dumps(manifest)))

    def namespace_owner(self, namespace):
        namespace = self.get("namespace", namespace)
        if namespace is None:
            raise KubeError("user namespace does not exist yet")
        return _dig(namespace, "metadata", "labels", OWNER)

    def delete(self, kind, name, namespace=None):
        args = ["delete", kind, name, "--ignore-not-found"]
        if namespace:
            args += ["-n", namespace]
        self._run(args)

    def pods_using_claim(self, namespace, claim):
        document = json.loads(self._run(["get", "pods", "-n", namespace, "-o", "json"]) or b"{}")
        users = []
        for pod in document.get("items") or []:
            volumes = _dig(pod, "spec", "volumes", default=[]) or []
            if any(_dig(v, "persistentVolumeClaim", "claimName") == claim for v in volumes):
                users.append(_dig(pod, "metadata", "name"))
        return users

    def ensure(self, manifest, namespace=None):
        kind = manifest["kind"]
        name = manifest["metadata"]["name"]
        existing = self.get(kind, name, namespace if kind != "PersistentVolume" else None)
        if existing is None:
            return self.create(manifest)
        verify_volume(existing, manifest)
        if kind == "PersistentVolume":
            self._verify_bound_claim(existing)
        return existing

    def _verify_bound_claim(self, volume):
        """A bound PV records the claim UID; it must still point at our claim."""
        claim = _dig(volume, "spec", "claimRef", default={})
        uid = claim.get("uid")
        if not uid:
            return
        current = self.get("persistentvolumeclaim", claim.get("name"), claim.get("namespace"))
        if current is None:
            raise Conflict("PersistentVolume is bound to a claim that no longer exists")
        if _dig(current, "metadata", "uid") != uid:
            raise Conflict("PersistentVolume claimRef UID does not match the live claim")
        if _dig(current, "spec", "volumeName") != volume["metadata"]["name"]:
            raise Conflict("claim is bound to a different volume")

    def wait_claim_bound(self, namespace, claim, capacity, timeout, sleep=time.sleep, volume=None):
        expected = quantity_bytes(capacity)
        deadline = time.monotonic() + timeout
        while True:
            current = self.get("persistentvolumeclaim", claim, namespace)
            if current is not None:
                phase = _dig(current, "status", "phase")
                bound = _dig(current, "status", "capacity", "storage")
                if phase == "Bound" and bound is not None:
                    try:
                        if quantity_bytes(bound) == expected and (volume is None
                                                                  or _dig(current, "spec", "volumeName") == volume):
                            return current
                    except ValueError:
                        pass
                if phase == "Lost":
                    raise KubeError("claim lost its volume")
            if time.monotonic() >= deadline:
                raise KubeError("claim did not become Bound before the timeout")
            sleep(2)


def require_kubectl(binary):
    if not shutil.which(binary):
        raise KubeError("kubectl is not available at the configured path")

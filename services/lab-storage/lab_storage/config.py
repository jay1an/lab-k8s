"""Operator configuration for the executor (root-owned, never user-writable)."""
import json
import os
from pathlib import Path
import re
import stat
from urllib.parse import urlparse

from . import model
from .compat import storage

FIELDS = {
    "version", "storage", "stateDir", "kubectl", "kubeconfig", "helper", "device", "socket", "tokenFile",
    "allowedPeerUids", "defaultInodeLimit", "minimumQuotaMib", "timeoutSeconds", "trustedUid",
    "applyPublicClaims", "nfsExport", "runner",
}
STORAGE_FIELDS = {
    "version", "purpose", "mountpoint", "filesystem_uuid", "storage_root",
    "nfs_server", "allowed_networks", "public_capacity_mib",
}
EXPORT_FIELDS = {"enabled", "exportsFile"}
RUNNER_FIELDS = {"endpoint", "tokenFile", "runnerId", "pollSeconds", "leaseSeconds", "caFile"}


def _path(value, label):
    storage.absolute(value)
    return value


def _file_path(value, label):
    """Absolute path that may contain dots (certificates, exports fragments)."""
    if (not isinstance(value, str) or len(value) > 400
            or not re.fullmatch(r"/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+", value)):
        raise ValueError(label + " must be a canonical absolute path")
    return value


def _socket_path(value):
    """Unix sockets allow dots and are length-limited by sockaddr_un."""
    if (not isinstance(value, str) or len(value.encode()) > 100
            or not re.fullmatch(r"/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+", value)):
        raise ValueError("socket must be a short canonical absolute path")
    return value


def _endpoint(value):
    if not isinstance(value, str) or len(value) > 300:
        raise ValueError("runner endpoint must be an absolute URL")
    parsed = urlparse(value)
    if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.query or parsed.fragment:
        raise ValueError("runner endpoint must be an absolute https URL without query")
    loopback = parsed.hostname in ("127.0.0.1", "::1", "localhost")
    if parsed.scheme != "https" and not loopback:
        raise ValueError("plain HTTP is only accepted on loopback for tests")
    if "/api/v2/lab/platform" in value:
        raise ValueError("runner endpoint must be the internal listener, not the public /api/v2/lab/platform prefix")
    return value.rstrip("/")


def load(path):
    path = Path(path)
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_mode & 0o077:
        raise ValueError("configuration must be a private regular file owned by the operator")
    if st.st_uid != 0 and st.st_uid != os.getuid():
        raise ValueError("configuration has an unexpected owner")
    value = storage.strict_json(path.read_text())
    return validate(value)


def validate(value):
    if not isinstance(value, dict) or set(value) != FIELDS:
        raise ValueError("configuration has unknown or missing fields")
    if type(value["version"]) is not int or value["version"] != 1:
        raise ValueError("unsupported configuration version")
    store = value["storage"]
    if not isinstance(store, dict) or set(store) != STORAGE_FIELDS:
        raise ValueError("storage section has unknown or missing fields")
    # The reviewed v1 contract owns every storage rule; validate through it with a
    # placeholder identity and never persist the placeholder.
    base = dict(store)
    base["users"] = [{"id": "11111111-1111-4111-8111-111111111111", "uid": 10000,
                      "project_id": 100000, "quota_mib": 1, "inode_limit": 128}]
    storage.config(base)

    result = dict(value)
    for key in ("stateDir", "tokenFile", "kubeconfig", "helper", "device", "kubectl"):
        result[key] = _path(value[key], key)
    result["socket"] = _socket_path(value["socket"])
    if not result["device"].startswith("/dev/"):
        raise ValueError("device must name a block device under /dev")
    if result["stateDir"] == "/":
        raise ValueError("stateDir must be a dedicated directory")

    export = value["nfsExport"]
    if not isinstance(export, dict) or set(export) != EXPORT_FIELDS or type(export["enabled"]) is not bool:
        raise ValueError("nfsExport must contain enabled and exportsFile")
    result["nfsExport"] = {"enabled": export["enabled"],
                           "exportsFile": _file_path(export["exportsFile"], "exportsFile")}

    runner = value["runner"]
    if not isinstance(runner, dict) or set(runner) != RUNNER_FIELDS:
        raise ValueError("runner section has unknown or missing fields")
    ca = runner["caFile"]
    result["runner"] = {
        "endpoint": _endpoint(runner["endpoint"]),
        "tokenFile": _path(runner["tokenFile"], "runner.tokenFile"),
        "runnerId": runner["runnerId"],
        "pollSeconds": _bounded(runner["pollSeconds"], 2, 300, "runner.pollSeconds"),
        "leaseSeconds": _bounded(runner["leaseSeconds"], 10, 600, "runner.leaseSeconds"),
        "caFile": None if ca is None else _file_path(ca, "runner.caFile"),
    }
    if not isinstance(runner["runnerId"], str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,62}", runner["runnerId"]):
        raise ValueError("runnerId must be a lowercase DNS label")

    uids = value["allowedPeerUids"]
    if not isinstance(uids, list) or not uids or len(uids) > 16 or any(type(u) is not int or u < 0 for u in uids):
        raise ValueError("allowedPeerUids must be a short list of uids")
    result["allowedPeerUids"] = sorted(set(uids))
    for key, low, high in (("defaultInodeLimit", 128, 2147483647), ("minimumQuotaMib", 1, 1048576),
                           ("timeoutSeconds", 10, 3600), ("trustedUid", 0, 2147483647)):
        result[key] = _bounded(value[key], low, high, key)
    if type(value["applyPublicClaims"]) is not bool:
        raise ValueError("applyPublicClaims must be boolean")
    result["storage"] = store
    return result


def _bounded(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(label + " is outside the accepted range")
    return value


def storage_config(c, users):
    """Build the exact v1 document consumed by ``storage.prepare``."""
    return storage.config({**c["storage"], "users": users})


def dumps(c):
    return json.dumps(c, indent=2, sort_keys=True) + "\n"

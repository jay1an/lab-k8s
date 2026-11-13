"""Operator configuration for the executor (root-owned, never user-writable)."""
import json
import os
from pathlib import Path
import stat

from . import model
from .compat import storage

FIELDS = {
    "version", "storage", "stateDir", "kubectl", "kubeconfig", "helper", "device", "socket", "tokenFile",
    "allowedPeerUids", "namespacePrefix", "claimPrefix", "defaultInodeLimit",
    "minimumQuotaMib", "timeoutSeconds", "trustedUid", "applyPublicClaims",
}
STORAGE_FIELDS = {
    "version", "purpose", "mountpoint", "filesystem_uuid", "storage_root",
    "nfs_server", "allowed_networks", "public_capacity_mib",
}


def _path(value, label):
    storage.absolute(value)
    return value


def _socket_path(value):
    """Unix sockets allow dots and are length-limited by sockaddr_un."""
    import re
    if (not isinstance(value, str) or len(value.encode()) > 100
            or not re.fullmatch(r"/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+", value)):
        raise ValueError("socket must be a short canonical absolute path")
    return value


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
    if result["stateDir"] in (store["storage_root"], store["mountpoint"]):
        raise ValueError("executor state must live outside tenant storage")
    uids = value["allowedPeerUids"]
    if not isinstance(uids, list) or not uids or len(uids) > 16 or any(type(u) is not int or u < 0 for u in uids):
        raise ValueError("allowedPeerUids must be a short list of uids")
    result["allowedPeerUids"] = sorted(set(uids))
    for key in ("namespacePrefix", "claimPrefix"):
        if not model.USERNAME.fullmatch(value[key] or ""):
            raise ValueError(key + " must be a lowercase DNS label")
    for key, low, high in (("defaultInodeLimit", 128, 2147483647), ("minimumQuotaMib", 1, 1048576),
                           ("timeoutSeconds", 10, 3600), ("trustedUid", 0, 2147483647)):
        if type(value[key]) is not int or not low <= value[key] <= high:
            raise ValueError(key + " is outside the accepted range")
    if type(value["applyPublicClaims"]) is not bool:
        raise ValueError("applyPublicClaims must be boolean")
    result["storage"] = store
    return result


def storage_config(c, users):
    """Build the exact v1 document consumed by ``storage.prepare``."""
    return storage.config({**c["storage"], "users": users})


def dumps(c):
    return json.dumps(c, indent=2, sort_keys=True) + "\n"

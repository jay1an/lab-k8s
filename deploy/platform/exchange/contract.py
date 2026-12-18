"""Static, single-storage_id Retain PV/PVC candidate generation for an independent export."""
from __future__ import annotations
import json
import pathlib
import re
import uuid

HEX32 = re.compile(r"^[a-f0-9]{32}$")
ROOT_DEFAULT = "/exports/exchange"
FORBIDDEN_PREFIXES = ("/nas", "/mnt/nas", "/exports")
class ExchangeError(Exception):
    pass

def require(ok, msg):
    if not ok: raise ExchangeError(msg)

def validate_binding(b):
    require(isinstance(b, dict), "binding must be an object")
    require(isinstance(b.get("storage_id"), str) and HEX32.fullmatch(b["storage_id"]), "invalid storage_id")
    coder = b.get("coder_uuid")
    require(isinstance(coder, str) and uuid.UUID(coder) is not None, "invalid coder_uuid")
    require(isinstance(b.get("nc_uid"), str) and b["nc_uid"].strip() and not any(c in b["nc_uid"] for c in "/\x00"), "invalid nc_uid")
    uid = b.get("posix_uid")
    require(type(uid) is int and 1000 <= uid <= 2**31 - 2 and uid not in (0, 99), "posix_uid must be a distinct ordinary uid")
    require(type(b.get("enabled")) is bool, "enabled must be boolean")
    require(type(b.get("generation")) is int and b["generation"] > 0, "invalid generation")
    return b

def validate_bindings(bindings):
    require(isinstance(bindings, list) and bindings, "bindings must be non-empty")
    seen = {"storage_id": set(), "coder_uuid": set(), "nc_uid": set(), "posix_uid": set()}
    for b in bindings:
        validate_binding(b)
        for key in seen:
            require(b[key] not in seen[key], "duplicate/merged " + key)
            seen[key].add(b[key])
    return bindings

def validate_export(server, export_path, export_root=ROOT_DEFAULT, clients=None, squash="root_squash", storage_id=""):
    require(isinstance(server, str) and server, "NAS server required")
    require(isinstance(export_root, str) and export_root.startswith("/") and ".." not in export_root.split("/"), "unsafe export root")
    root = export_root.rstrip("/")
    require(root not in ("", "/exports"), "export root must be a dedicated child, not /exports or /")
    require(not any(root == p or root.startswith(p + "/") for p in ("/nas", "/mnt/nas")), "existing /nas or parent cannot be used")
    path = pathlib.PurePosixPath(export_path)
    require(path.is_absolute() and ".." not in path.parts, "unsafe export path")
    require(str(path) == root + "/" + storage_id, "export must be exactly <export_root>/<storage_id>")
    require(path.parts[0] == "/" and len(path.parts) == len(pathlib.PurePosixPath(root).parts) + 1, "only one storage_id child may be exported")
    require(squash == "root_squash", "root_squash is required; all_squash merges ordinary UIDs")
    require(isinstance(clients, list) and clients and all(isinstance(x, str) and x for x in clients), "explicit node client allowlist required")
    return str(path)

def candidate(bindings, server, export_root=ROOT_DEFAULT, namespace=None, clients=None, storage="1Gi", enable=False):
    validate_bindings(bindings)
    require(isinstance(server, str) and server, "server required")
    # namespace is retained as a compatibility parameter but every claim gets its own
    # coder-u-<coder_uuid> namespace. A shared coder-exchange namespace is never emitted.
    require(storage and isinstance(storage, str), "storage required")
    objects = []
    for b in bindings:
        require(b["enabled"] or not enable, "disabled binding cannot be enabled")
        export_path = validate_export(server, (export_root.rstrip("/") + "/" + b["storage_id"]), export_root, clients, "root_squash", b["storage_id"])
        name = "exchange-" + b["storage_id"]
        user_namespace = "coder-u-" + b["coder_uuid"]
        annotations = {"lab.apple1ab.site/exchange-enabled": "true" if enable else "false",
                       "lab.apple1ab.site/storage-id": b["storage_id"],
                       "lab.apple1ab.site/posix-uid": str(b["posix_uid"]),
                       "lab.apple1ab.site/generation": str(b["generation"])}
        pv = {"apiVersion": "v1", "kind": "PersistentVolume",
              "metadata": {"name": name, "annotations": dict(annotations)},
              "spec": {"capacity": {"storage": storage}, "accessModes": ["ReadWriteMany"],
                       "persistentVolumeReclaimPolicy": "Retain", "storageClassName": "",
                       "mountOptions": ["vers=4.1", "hard", "nosuid", "nodev", "noexec"],
                       "claimRef": {"namespace": user_namespace, "name": name},
                       "nfs": {"server": server, "path": export_path}}}
        pvc = {"apiVersion": "v1", "kind": "PersistentVolumeClaim",
               "metadata": {"name": name, "namespace": user_namespace, "annotations": dict(annotations)},
               "spec": {"accessModes": ["ReadWriteMany"], "storageClassName": "", "volumeName": name,
                        "resources": {"requests": {"storage": storage}}}}
        objects.append({"binding": b, "pv": pv, "pvc": pvc})
    return {"schema": 1, "enabled": bool(enable), "namespace": "per-user-coder-u", "clients": list(clients or []),
            "exportRoot": export_root, "objects": objects,
            "requirements": ["nas_export_path", "root_squash", "uid_preservation", "client_nodes",
                             "quota", "disk_full", "network_isolation", "backup_restore"]}

"""R50 Longhorn storage-class, per-person PVC and pending/projection validation."""
from __future__ import annotations
import json, pathlib, re, uuid
HEX32 = re.compile(r"^[a-f0-9]{32}$")
class ExchangeError(ValueError):
    pass
CLASS = "lab-exchange-longhorn"
CAPACITY = 10737418240
COMPUTE_SELECTOR = "lab.example/role:compute"

def require(ok, msg):
    if not ok: raise ExchangeError(msg)

def validate_binding(b):
    require(isinstance(b, dict), "binding object")
    require(isinstance(b.get("storage_id"), str) and HEX32.fullmatch(b["storage_id"]), "storage_id")
    require(isinstance(b.get("coder_uuid"), str), "coder_uuid")
    try: uuid.UUID(b["coder_uuid"])
    except Exception: raise ValueError("coder_uuid")
    require(isinstance(b.get("nc_uid"), str) and b["nc_uid"] and "/" not in b["nc_uid"], "nc_uid")
    require(type(b.get("posix_uid")) is int and 1000 <= b["posix_uid"] <= 2**31 - 2 and b["posix_uid"] not in (0, 99), "posix_uid")
    require(type(b.get("enabled")) is bool, "enabled")
    require(type(b.get("generation")) is int and b["generation"] > 0, "generation")
    return b

def validate_exchange(record, binding, phase):
    require(isinstance(record, dict), "exchange record")
    x = record.get("exchange")
    require(isinstance(x, dict), "exchange field")
    require(x.get("storage_id") == binding["storage_id"], "storage_id mismatch")
    require(x.get("claim") == "exchange-" + binding["storage_id"], "claim mismatch")
    require(x.get("posix_uid") == binding["posix_uid"], "posix_uid mismatch")
    require(x.get("capacity_bytes") == CAPACITY, "capacity_bytes mismatch")
    require(x.get("generation") == binding["generation"], "generation mismatch")
    require(x.get("phase") == phase, "phase mismatch")
    if phase in ("pending",):
        require(x.get("pvc_uid") == "" and x.get("volume_handle") == "", "pending must not claim an observed volume")
    else:
        require(isinstance(x.get("pvc_uid"), str) and x["pvc_uid"], "pvc_uid required")
        require(isinstance(x.get("volume_handle"), str) and x["volume_handle"], "volume_handle required")
    return x

def validate_fixture(row, enabled=True):
    require(isinstance(row, dict), "fixture row")
    b = validate_binding(row.get("binding"))
    require(b["enabled"] is enabled, "binding enabled must be explicit " + str(enabled))
    require(row.get("namespace") == "coder-u-" + b["coder_uuid"], "namespace must match coder_uuid")
    validate_exchange(row.get("pending"), b, "pending")
    validate_exchange(row.get("ready"), b, "ready")
    revoked_binding = validate_binding(row.get("revoked_binding"))
    require(revoked_binding["storage_id"] == b["storage_id"] and revoked_binding["enabled"] is False and
            revoked_binding["generation"] == b["generation"] + 1, "revoked binding mismatch")
    validate_exchange(row.get("revoked"), revoked_binding, "revoked")
    return row

def storage_class():
    return {"apiVersion": "storage.k8s.io/v1", "kind": "StorageClass",
            "metadata": {"name": CLASS}, "provisioner": "driver.longhorn.io",
            "reclaimPolicy": "Retain", "allowVolumeExpansion": True, "volumeBindingMode": "Immediate",
            "parameters": {"numberOfReplicas": "2", "dataLocality": "disabled", "fsType": "ext4",
                           "shareManagerNodeSelector": COMPUTE_SELECTOR}}

def validate_pending_row(row):
    require(isinstance(row, dict), "pending row object")
    b = validate_binding(row.get("binding"))
    require(b["enabled"] is True, "candidate binding must be enabled")
    require(row.get("namespace") == "coder-u-" + b["coder_uuid"], "namespace must match coder_uuid")
    if "ready" in row or "revoked" in row:
        # Legacy full fixture rows remain accepted, while pending-only rows need no future values.
        validate_fixture(row)
    else:
        validate_exchange(row.get("pending"), b, "pending")
    return b

def pending_pvc(row, enabled=False):
    b = validate_binding(row["binding"])
    return {"apiVersion": "v1", "kind": "PersistentVolumeClaim",
            "metadata": {"name": "exchange-" + b["storage_id"], "namespace": "coder-u-" + b["coder_uuid"],
                         "labels": {"lab.example/owner-id": b["coder_uuid"]},
                         "annotations": {"lab.example/exchange-enabled": "true" if enabled else "false",
                                         "lab.example/storage-id": b["storage_id"],
                                         "lab.example/exchange-storage-id": b["storage_id"],
                                         "lab.example/generation": str(b["generation"])}},
            "spec": {"accessModes": ["ReadWriteMany"], "storageClassName": CLASS, "volumeMode": "Filesystem",
                     "resources": {"requests": {"storage": "10Gi"}}}}

def candidate(rows, enable=False):
    require(isinstance(rows, list) and rows, "rows required")
    seen = {"storage_id": set(), "coder_uuid": set(), "nc_uid": set(), "posix_uid": set()}
    objects = []
    for row in rows:
        b = validate_pending_row(row)
        for key in seen:
            require(b[key] not in seen[key], "duplicate/merged " + key); seen[key].add(b[key])
        objects.append({"binding": b, "namespace": row["namespace"], "claim": "exchange-" + b["storage_id"],
                        "pvc": pending_pvc(row, enable), "pending": row["pending"]})
    result = {"schema": 1, "enabled": bool(enable), "storageClass": storage_class(),
              "objects": objects, "capacityBytes": CAPACITY, "defaultEnabled": False,
              "note": "pending candidates only; ready requires a verified observation"}
    return result

def validate_candidate(c):
    require(isinstance(c, dict) and c.get("schema") == 1 and c.get("enabled") is True, "candidate disabled/invalid")
    require(c.get("storageClass") == storage_class(), "storage class differs")
    require(isinstance(c.get("objects"), list) and c["objects"], "objects missing")
    ids = {k: set() for k in ("storage_id", "coder_uuid", "nc_uid", "posix_uid")}
    for o in c["objects"]:
        b = validate_binding(o.get("binding"))
        require(b["enabled"] is True, "candidate binding is disabled")
        for key in ids:
            require(b[key] not in ids[key], "duplicate candidate " + key); ids[key].add(b[key])
        require(o.get("namespace") == "coder-u-" + b["coder_uuid"], "namespace mismatch")
        require(o.get("claim") == "exchange-" + b["storage_id"], "claim mismatch")
        require(o.get("pvc") == pending_pvc({"binding": b}, c.get("enabled")), "PVC differs")
        validate_exchange(o.get("pending"), b, "pending")
    return c

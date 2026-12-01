"""Read-only storage usage/location observations for W2 (R30F).

Real Longhorn chain: owner binding -> PVC.spec.volumeName -> PV.spec.csi.volumeHandle
-> Volume + replicas.longhorn.io (spec.volumeName) -> Replica.spec.nodeID/diskID/diskPath
-> Longhorn Node disks. Replica location never uses currentNodeID/workspace/share-manager.
NFS usage comes from quota-helper and keeps a real zero distinct from missing/failed reads.
"""
import datetime
import json
import os
import pathlib
import threading

from . import model


class ObservationError(RuntimeError):
    pass


def _now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _load_registry(path):
    document = json.loads(pathlib.Path(path).read_text())
    if not isinstance(document, dict) or document.get("version") != 1:
        raise ObservationError("unsupported storage registry")
    if not isinstance(document.get("users"), dict):
        raise ObservationError("registry has no users")
    return document


def _meta(obj):
    return (obj or {}).get("metadata") or {}


class NFSQuotaObserver:
    """Sample a legacy NFS Home without a workspace/agent."""

    def __init__(self, registry_path, backend, mountpoint):
        self.registry_path = pathlib.Path(registry_path)
        self.backend = backend
        self.mountpoint = mountpoint
        self._lock = threading.Lock()

    def sample(self, owner_id):
        owner_id = model.canonical_uuid(owner_id)
        with self._lock:
            document = _load_registry(self.registry_path)
        user = document["users"].get(owner_id)
        if user is None or not user.get("binding"):
            raise ObservationError("owner has no registered home binding")
        project = user["project_id"]
        binding = user["binding"]
        try:
            quota = self.backend.quota(project)
            state = self.backend.state()
        except Exception as error:  # noqa: BLE001
            return self._unavailable(owner_id, binding, str(error))
        used = quota.get("bytesUsed")
        state_ok = bool(state.get("accounting") and state.get("enforcement"))
        if isinstance(used, bool) or not isinstance(used, int) or used < 0:
            return self._unavailable(owner_id, binding, "quota bytesUsed missing/invalid")
        if not state_ok:
            return self._unavailable(owner_id, binding, "quota accounting/enforcement unknown")
        blocks = quota.get("blocks")
        hard = blocks * 1024 if isinstance(blocks, int) and not isinstance(blocks, bool) and blocks > 0 else None
        inodes_used = quota.get("inodesUsed")
        try:
            stat = os.statvfs(self.mountpoint)
            free = stat.f_bavail * stat.f_frsize
        except OSError:
            free = None
        return {"owner_id": owner_id, "volume": binding.get("volume"),
                "measurement": {"kind": "project_quota", "source": "quota-helper",
                                "status": "fresh", "project_id": project,
                                "used_bytes": used, "hard_limit_bytes": hard,
                                "inode_used": inodes_used if isinstance(inodes_used, int) else None,
                                "filesystem_available_bytes": free, "sampled_at": _now()}}

    def _unavailable(self, owner_id, binding, reason):
        return {"owner_id": owner_id, "volume": binding.get("volume"),
                "measurement": {"kind": "project_quota", "source": "quota-helper",
                                "status": "unavailable", "project_id": None,
                                "used_bytes": None, "hard_limit_bytes": None,
                                "inode_used": None, "filesystem_available_bytes": None,
                                "sampled_at": _now(), "reason": str(reason)[:120]}}


class LonghornLocator:
    """Resolve a registered claim/PV to actual replicas.longhorn.io objects."""

    def __init__(self, client, registry_path):
        self.client = client
        self.registry_path = pathlib.Path(registry_path)

    def locate(self, owner_id):
        owner_id = model.canonical_uuid(owner_id)
        document = _load_registry(self.registry_path)
        user = document["users"].get(owner_id)
        if user is None or not user.get("binding"):
            raise ObservationError("owner has no registered binding")
        binding = user["binding"]
        namespace, claim, pv_name = binding.get("namespace"), binding.get("claim"), binding.get("volume")
        if not (namespace and claim and pv_name):
            raise ObservationError("binding lacks namespace/claim/volume")
        try:
            pvc = self.client.get("PersistentVolumeClaim", claim, namespace)
            pv = self.client.get("PersistentVolume", pv_name)
        except Exception as error:  # noqa: BLE001
            return self._unknown(owner_id, pv_name, str(error))
        if not pvc or not pv:
            return self._unknown(owner_id, pv_name, "claim or PV missing")
        meta, spec = _meta(pvc), pvc.get("spec") or {}
        pv_meta, pv_spec = _meta(pv), pv.get("spec") or {}
        claim_ref = pv_spec.get("claimRef") or {}
        csi = pv_spec.get("csi") or {}
        if spec.get("volumeName") != pv_name:
            return self._unknown(owner_id, pv_name, "PVC.spec.volumeName does not match registered PV")
        if (claim_ref.get("name"), claim_ref.get("namespace")) != (claim, namespace):
            return self._unknown(owner_id, pv_name, "PV claimRef does not match registered claim")
        if claim_ref.get("uid") and claim_ref.get("uid") != meta.get("uid"):
            return self._unknown(owner_id, pv_name, "PV claimRef UID does not match PVC")
        if csi.get("driver") != "driver.longhorn.io":
            return self._unknown(owner_id, pv_name, "PV is not a Longhorn volume")
        handle = csi.get("volumeHandle")
        if not handle:
            return self._unknown(owner_id, pv_name, "PV has no volumeHandle")
        try:
            volume = self.client.get("Volume", handle, "longhorn-system")
        except Exception as error:  # noqa: BLE001
            return self._unknown(owner_id, pv_name, str(error))
        if not volume:
            return self._unknown(owner_id, pv_name, "Longhorn Volume CR missing")
        try:
            replicas = self.client.list("Replica", namespace="longhorn-system")
        except Exception as error:  # noqa: BLE001
            return self._unknown(owner_id, pv_name, "replica list failed: " + str(error))
        items = replicas.get("items", []) if isinstance(replicas, dict) else []
        nodes = []
        for replica in items:
            rspec = replica.get("spec") or {}
            if rspec.get("volumeName") != handle:
                continue
            node_id = rspec.get("nodeID")
            disk_id = rspec.get("diskID")
            if not node_id:
                continue
            disk_path = rspec.get("diskPath") or self._disk_path(node_id, disk_id)
            entry = {"name": node_id, "disk_path": disk_path}
            failed = rspec.get("failedAt")
            if failed:
                entry["failedAt"] = failed
            nodes.append(entry)
        observed = _now()
        if not nodes:
            return self._unknown(owner_id, pv_name, "no replica observed for volume")
        return {"owner_id": owner_id, "volume": pv_name, "handle": handle, "kind": "longhorn",
                "status": "fresh", "nodes": nodes, "observed_at": observed,
                "attach_node": (volume.get("status") or {}).get("currentNodeID")}

    def _disk_path(self, node_id, disk_id):
        if not disk_id:
            return None
        try:
            node = self.client.get("Node", node_id, "longhorn-system")
        except Exception:  # noqa: BLE001
            return None
        if not node:
            return None
        status = (node.get("status") or {}).get("diskStatus") or {}
        for key, info in status.items():
            if key == disk_id or info.get("diskUUID") == disk_id:
                return info.get("diskPath")
        spec = (node.get("spec") or {}).get("disks") or {}
        for key, info in spec.items():
            if key == disk_id:
                return info.get("path")
        return None

    def _unknown(self, owner_id, volume, reason):
        return {"owner_id": owner_id, "volume": volume, "kind": "longhorn",
                "status": "unavailable", "nodes": [], "observed_at": _now(),
                "reason": str(reason)[:120]}


class NFSLocator:
    """Location from trusted backend registration, not an IP guess."""

    def __init__(self, registry_path, node_name, storage_root):
        self.registry_path = pathlib.Path(registry_path)
        self.node_name = node_name
        self.storage_root = storage_root

    def locate(self, owner_id):
        owner_id = model.canonical_uuid(owner_id)
        document = _load_registry(self.registry_path)
        user = document["users"].get(owner_id)
        if user is None or not user.get("binding"):
            raise ObservationError("owner has no registered binding")
        binding = user["binding"]
        if not binding.get("volume"):
            raise ObservationError("binding lacks volume")
        return {"owner_id": owner_id, "volume": binding["volume"], "kind": "nfs",
                "status": "fresh", "nodes": [{"name": self.node_name,
                                              "disk_path": self.storage_root}],
                "observed_at": _now()}


def producer_document(owner_id, volume_name, measurement=None, location=None, backend_kind=None):
    """Convert valid observations to W2 shape; omit unknown usage/location parts."""
    measurement = measurement or {}
    location = location or {}
    used = measurement.get("used_bytes")
    usage_valid = (measurement.get("status") == "fresh"
                   and isinstance(used, int) and not isinstance(used, bool) and used >= 0
                   and measurement.get("project_id") is not None)
    nodes = location.get("nodes") or []
    location_valid = (location.get("kind") in ("nfs", "longhorn")
                      and location.get("status") in ("fresh", "stale") and bool(nodes))
    if not usage_valid and not location_valid:
        return None
    document = {
        "owner_id": model.canonical_uuid(owner_id),
        "volume_name": volume_name,
        "backend_kind": backend_kind or location.get("kind") or measurement.get("kind") or "nfs",
        "observed_at": (measurement.get("sampled_at") if usage_valid else location.get("observed_at")) or _now(),
    }
    if usage_valid:
        document["usage"] = {
            "project_id": measurement.get("project_id"),
            "used_bytes": used,
            "source": "project_quota",
            "observed_at": measurement.get("sampled_at") or document["observed_at"],
            "status": measurement.get("status"),
        }
    if location_valid:
        document["location"] = {
            "kind": location.get("kind"),
            "status": location.get("status"),
            "nodes": nodes,
            "observed_at": location.get("observed_at") or _now(),
        }
    return document

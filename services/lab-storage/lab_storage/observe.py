"""Read-only storage usage/location observations for W2 (R30).

NFS usage comes from the trusted quota-helper project quota, independent of any
workspace/agent. Longhorn location comes from the registered Volume CR replicas,
never from currentNodeID, workload node or share-manager. Failures keep fields null
and mark unavailable; a real zero is preserved.
"""
import datetime
import json
import pathlib
import threading

from . import model


class ObservationError(RuntimeError):
    pass


def _now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _load_registry(path):
    document = json.loads(pathlib.Path(path).read_text())
    if document.get("version") != 1 or "users" not in document:
        raise ObservationError("unsupported storage registry")
    return document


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
        except Exception as error:  # noqa: BLE001 - sanitized
            return {"owner_id": owner_id, "volume": binding.get("volume"),
                    "measurement": {"kind": "project_quota", "source": "quota-helper",
                                    "status": "unavailable", "used_bytes": None,
                                    "hard_limit_bytes": None, "inode_used": None,
                                    "filesystem_available_bytes": None, "sampled_at": _now(),
                                    "reason": str(error)[:120]}}
        used = quota.get("bytesUsed")
        blocks = quota.get("blocks")
        hard = blocks * 1024 if isinstance(blocks, int) and blocks > 0 else None
        inodes_used = quota.get("inodesUsed")
        try:
            import os
            free = os.statvfs(self.mountpoint).f_bavail * os.statvfs(self.mountpoint).f_frsize
        except OSError:
            free = None
        status = "fresh" if state.get("accounting") and state.get("enforcement") else "unavailable"
        return {"owner_id": owner_id, "volume": binding.get("volume"),
                "measurement": {"kind": "project_quota", "source": "quota-helper",
                                "status": status,
                                "used_bytes": used if isinstance(used, int) else None,
                                "hard_limit_bytes": hard,
                                "inode_used": inodes_used if isinstance(inodes_used, int) else None,
                                "filesystem_available_bytes": free,
                                "sampled_at": _now()}}


class LonghornLocator:
    """Resolve a registered claim/PV to actual Longhorn replica nodes/disks."""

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
        claim, pv = binding.get("claim"), binding.get("volume")
        if not claim or not pv:
            raise ObservationError("binding lacks claim/volume")
        try:
            claim_obj = self.client.get("PersistentVolumeClaim", claim, binding["namespace"])
            pv_obj = self.client.get("PersistentVolume", pv)
        except Exception as error:  # noqa: BLE001
            return self._unknown(owner_id, pv, str(error))
        if claim_obj is None or pv_obj is None:
            return self._unknown(owner_id, pv, "claim or PV missing")
        if (pv_obj.get("spec") or {}).get("csi", {}).get("driver") != "driver.longhorn.io":
            return self._unknown(owner_id, pv, "PV is not a Longhorn volume")
        volume_name = pv
        try:
            volume = self.client.get("Volume", volume_name, "longhorn-system")
        except Exception as error:  # noqa: BLE001
            return self._unknown(owner_id, pv, str(error))
        if volume is None:
            return self._unknown(owner_id, pv, "Longhorn Volume CR missing")
        replicas = (volume.get("status") or {}).get("replicas") or []
        nodes = []
        for replica in replicas:
            node_id = replica.get("nodeID") or replica.get("nodeId")
            disk = replica.get("diskID") or replica.get("diskId")
            if not node_id:
                continue
            disk_path = None
            try:
                node = self.client.get("Node", node_id, "longhorn-system")
                if node:
                    for disk_id, info in ((node.get("status") or {}).get("diskStatus") or {}).items():
                        if disk and disk_id == disk:
                            disk_path = (info.get("disk") or {}).get("path")
            except Exception:  # noqa: BLE001
                disk_path = None
            nodes.append({"name": node_id, "disk_path": disk_path})
        observed = _now()
        if not nodes:
            return {"owner_id": owner_id, "volume": pv, "kind": "longhorn",
                    "status": "unavailable", "nodes": [], "observed_at": observed,
                    "attach_node": (volume.get("status") or {}).get("currentNodeID"),
                    "reason": "no replica node observed"}
        return {"owner_id": owner_id, "volume": pv, "kind": "longhorn",
                "status": "fresh", "nodes": nodes, "observed_at": observed,
                "attach_node": (volume.get("status") or {}).get("currentNodeID")}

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


def producer_document(owner_id, volume, measurement=None, location=None):
    return {"version": 1, "owner_id": owner_id, "volume": volume,
            "measurement": measurement, "location": location}

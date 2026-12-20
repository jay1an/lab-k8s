"""Read-only stop-write evidence adapter for a single exchange account.

It never stops a workspace, revokes authorization or writes to the source. A daily backup must
present a fresh trusted observation showing no active writer/DAV, blocked rebuild, matching PVC/PV/
volume identity and a readable read-only `files` source. Otherwise the caller must skip and alert.
"""
from __future__ import annotations
import os, pathlib, datetime, stat
try:
    from . import contract
except ImportError:
    import contract

class StopEvidenceError(contract.ExchangeError):
    def __init__(self, message, status="skipped"):
        super().__init__(message)
        self.status = status

TRUSTED_COLLECTORS = ("coordinator", "lab-control", "lab-ops", "admin-console")

def require(ok, msg):
    if not ok: raise StopEvidenceError(msg)

def _time(value):
    require(isinstance(value, str) and value, "observed_at required")
    try:
        t = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        raise StopEvidenceError("observed_at invalid")
    require(t.tzinfo is not None and t.utcoffset() == datetime.timedelta(0), "observed_at must be UTC")
    return t.astimezone(datetime.timezone.utc)

def validate(evidence, binding, source_path, now=None, max_age_seconds=300):
    contract.validate_binding(binding)
    require(isinstance(evidence, dict) and evidence.get("schema") == 1, "stop evidence schema/object required")
    require(evidence.get("verified") is True, "observation failed/not verified")
    require(evidence.get("state") in ("stopped", "snapshot"), "stopped or snapshot state required")
    require(evidence.get("collector") in TRUSTED_COLLECTORS, "trusted management collector required")
    observed = _time(evidence.get("observed_at"))
    now = now if now is not None else datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None: now = now.replace(tzinfo=datetime.timezone.utc)
    require(observed <= now + datetime.timedelta(seconds=60), "evidence timestamp is in the future")
    require((now - observed).total_seconds() <= max_age_seconds, "stop evidence is stale/expired")
    record = evidence.get("binding") if isinstance(evidence.get("binding"), dict) else evidence
    for field in ("storage_id", "coder_uuid", "nc_uid", "posix_uid", "generation"):
        require(field in record and record.get(field) == binding.get(field), "evidence identity/generation mismatch: " + field)
    ns = "coder-u-" + binding["coder_uuid"]; claim = "exchange-" + binding["storage_id"]
    require(evidence.get("namespace") == ns, "evidence namespace mismatch")
    pvc_uid = evidence.get("pvc_uid"); handle = evidence.get("volume_handle")
    require(isinstance(pvc_uid, str) and pvc_uid and isinstance(handle, str) and handle, "pvc_uid/volume_handle required")
    phase = evidence.get("phase")
    if binding["enabled"] is True:
        require(phase == "ready", "enabled binding requires ready observation")
    else:
        require(phase == "revoked" and evidence.get("retained") is True, "revoked binding requires revoked/retained observation")
    pvc = evidence.get("pvc") if isinstance(evidence.get("pvc"), dict) else {}
    require(pvc.get("uid") == pvc_uid and pvc.get("namespace") == ns and pvc.get("name", pvc.get("claim")) == claim,
            "PVC identity/namespace/claim mismatch")
    require(pvc.get("phase") == "Bound" and pvc.get("storageClassName") == contract.CLASS and
            (pvc.get("capacity_bytes") == contract.CAPACITY or pvc.get("capacity") in ("10Gi", contract.CAPACITY)), "PVC binding/capacity/class mismatch")
    pv = evidence.get("pv") if isinstance(evidence.get("pv"), dict) else {}
    ref = pv.get("claimRef") if isinstance(pv.get("claimRef"), dict) else {}
    require(ref.get("namespace") == ns and ref.get("name") == claim and ref.get("uid") == pvc_uid, "PV claimRef mismatch")
    require(pv.get("reclaimPolicy") == "Retain" and pv.get("csi", {}).get("driver") == "driver.longhorn.io" and
            pv.get("csi", {}).get("volumeHandle") == handle, "PV reclaim/CSI/volumeHandle mismatch")
    vol = evidence.get("volume") if isinstance(evidence.get("volume"), dict) else {}
    require(vol.get("name", vol.get("handle")) == handle and vol.get("robustness") == "healthy", "volume handle/health mismatch")
    w = evidence.get("workload") if isinstance(evidence.get("workload"), dict) else {}
    require(w.get("workspace_exists") is False, "workspace exists; not a stopped source")
    require(isinstance(w.get("active_pods"), list) and not w["active_pods"], "active workload pods present")
    require(w.get("dav_retired") is True, "DAV not retired")
    require(w.get("rebuild_blocked") is True, "workspace rebuild is not blocked")
    require(isinstance(w.get("orphan_writers"), list) and not w["orphan_writers"], "orphan writer present")
    mounts = w.get("mounts")
    require(isinstance(mounts, list), "mount observation missing")
    for m in mounts:
        require(isinstance(m, dict), "mount observation invalid")
        require(m.get("read_only") is True and m.get("mount_root") == "files", "writable or non-files workload mount")
        require(m.get("pvc_uid") == pvc_uid and m.get("volume_handle") == handle, "mount identity mismatch")
    source = evidence.get("source") if isinstance(evidence.get("source"), dict) else {}
    require(source.get("read_only") is True, "source is not read-only")
    require(source.get("mount_root") == "files", "source mount root must be files")
    require(source.get("uid") == binding["posix_uid"], "source UID mismatch")
    require(source.get("pvc_uid") == pvc_uid and source.get("volume_handle") == handle, "source volume identity mismatch")
    require(source.get("readable") is True, "source is not readable")
    require(isinstance(source.get("path"), str), "source path missing")
    actual = pathlib.Path(source_path)
    require(actual.is_dir() and not actual.is_symlink() and not pathlib.Path(source["path"]).is_symlink(), "source must be real files directory")
    require(pathlib.Path(source["path"]).resolve() == actual.resolve(), "source path differs from observed path")
    require(actual.name == "files", "only files subdirectory can be the source")
    try:
        require(os.access(actual, os.R_OK | os.X_OK), "source permission read failure")
    except PermissionError:
        raise StopEvidenceError("source permission read failure")
    return evidence

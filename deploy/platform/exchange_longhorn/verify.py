"""Real observation validator; pending/dry-run evidence never becomes ready."""
from __future__ import annotations
try:
    from . import contract
except ImportError:
    import contract

def _req(ok, problems, message):
    if not ok: problems.append(message)

def ready_from_observation(candidate, observation, storage_id=None):
    """Derive a *suggested* ready record from candidate pending + trusted observation only."""
    if not isinstance(candidate, dict) or not isinstance(observation, dict):
        return None
    objects = candidate.get("objects") if isinstance(candidate.get("objects"), list) else []
    matches = [o for o in objects if isinstance(o, dict) and isinstance(o.get("binding"), dict) and
               (storage_id is None or o["binding"].get("storage_id") == storage_id)]
    if len(matches) != 1:
        return None
    obj = matches[0]; b = obj["binding"]
    if observation.get("claim") != obj.get("claim") or observation.get("pvc_uid") is None or observation.get("volume_handle") is None:
        return None
    return {"exchange": {"storage_id": b["storage_id"], "claim": obj["claim"],
                         "posix_uid": b["posix_uid"], "capacity_bytes": contract.CAPACITY,
                         "generation": b["generation"], "phase": "ready",
                         "pvc_uid": observation.get("pvc_uid"), "volume_handle": observation.get("volume_handle")}}

def check_claim(candidate, ready_record, observation):
    """Check a bound PVC and PV. Replica and share-manager checks need an active mount."""
    problems = []
    try:
        contract.validate_candidate(candidate)
    except Exception as exc:
        problems.append("candidate: " + str(exc))
    ready = ready_record.get("exchange") if isinstance(ready_record, dict) else None
    if not isinstance(ready, dict):
        problems.append("ready record missing")
        return None, problems
    # locate matching candidate/pending record
    obj = None
    for o in (candidate.get("objects") if isinstance(candidate, dict) and isinstance(candidate.get("objects"), list) else []):
        if isinstance(o, dict) and o.get("binding", {}).get("storage_id") == ready.get("storage_id"):
            obj = o; break
    if obj is None:
        problems.append("no candidate binding for ready storage_id")
        return None, problems
    b = obj["binding"]
    try:
        contract.validate_exchange({"exchange": ready}, b, "ready")
    except Exception as exc:
        problems.append("ready: " + str(exc))
    if not isinstance(observation, dict):
        problems.append("observation missing")
        return None, problems
    # observation must be an actual cluster read, never a dry-run or self-declared pending.
    _req(observation.get("observed") is True, problems, "observed must be true")
    _req(observation.get("dry_run") in (None, False), problems, "dry-run is not scheduling evidence")
    _req(observation.get("source") in ("cluster", "readonly-observation"), problems, "observation source")
    _req(b.get("enabled") is True, problems, "binding must be enabled")
    _req(ready.get("generation") == b.get("generation") and obj.get("pending", {}).get("exchange", {}).get("generation") == b.get("generation"),
         problems, "stale/mismatched generation")
    if "generation" in observation:
        _req(observation.get("generation") == b.get("generation"), problems, "observation generation mismatch")
    if "posix_uid" in observation:
        _req(observation.get("posix_uid") == b.get("posix_uid"), problems, "observation posix_uid mismatch")
    _req(observation.get("namespace") == obj["namespace"], problems, "observation namespace")
    _req(observation.get("claim") == obj["claim"], problems, "observation claim")
    _req(observation.get("pvc_uid") == ready.get("pvc_uid"), problems, "pvc_uid observation mismatch")
    _req(observation.get("volume_handle") == ready.get("volume_handle"), problems, "volume_handle observation mismatch")
    pvc = observation.get("pvc") if isinstance(observation.get("pvc"), dict) else {}
    pv = observation.get("pv") if isinstance(observation.get("pv"), dict) else {}
    sc = observation.get("storageClass") if isinstance(observation.get("storageClass"), dict) else {}
    _req(pvc.get("uid") == ready.get("pvc_uid"), problems, "PVC UID")
    _req(pvc.get("phase") == "Bound" and pvc.get("storageClassName") == contract.CLASS, problems, "PVC phase/class")
    _req("ReadWriteMany" in (pvc.get("accessModes") or []), problems, "PVC accessModes")
    _req(str(pvc.get("capacity")) in (str(contract.CAPACITY), "10Gi"), problems, "PVC capacity")
    _req(pv.get("claimRef", {}).get("namespace") == obj["namespace"] and
         pv.get("claimRef", {}).get("name") == obj["claim"] and
         pv.get("claimRef", {}).get("uid") == ready.get("pvc_uid"), problems, "PV claimRef")
    _req(pv.get("reclaimPolicy") == "Retain" and pv.get("storageClassName") == contract.CLASS, problems, "PV reclaim/class")
    _req(pv.get("csi", {}).get("driver") == "driver.longhorn.io" and pv.get("csi", {}).get("volumeHandle") == ready.get("volume_handle"), problems, "CSI driver/volumeHandle")
    _req(sc.get("name") == contract.CLASS and sc.get("parameters", {}).get("numberOfReplicas") == "2" and
         sc.get("parameters", {}).get("shareManagerNodeSelector") == contract.COMPUTE_SELECTOR, problems, "StorageClass observation")
    return obj, problems


LEGACY_HOSTS = ("lab-t4-01", "lab-t4-02")


def verify(candidate, ready_record, observation, compute_nodes=LEGACY_HOSTS, require_bootstrap=True, *, storage_nodes=None):
    obj, problems = check_claim(candidate, ready_record, observation)
    if obj is None:
        return {"publishable": False, "ready": None, "policy_observation": None, "problems": problems}
    ready = ready_record["exchange"]
    b = obj["binding"]
    vol = observation.get("volume") if isinstance(observation.get("volume"), dict) else {}
    replicas = vol.get("replicas") if isinstance(vol.get("replicas"), list) else []
    nodes = [r.get("node") for r in replicas if isinstance(r, dict) and r.get("healthy") is True]
    storage = set(compute_nodes) if storage_nodes is None else set(storage_nodes)
    _req(len(replicas) == 2 and len(set(nodes)) == 2 and set(nodes) <= storage <= set(compute_nodes),
         problems, "two healthy replicas on distinct storage nodes")
    _req(vol.get("name") == ready.get("volume_handle") and vol.get("robustness") == "healthy", problems, "Longhorn volume identity/health")
    sm = observation.get("shareManager") if isinstance(observation.get("shareManager"), dict) else {}
    _req(sm.get("ready") is True and sm.get("node") in compute_nodes, problems, "compute share manager")
    if require_bootstrap:
        boot = observation.get("bootstrap") if isinstance(observation.get("bootstrap"), dict) else {}
        _req(boot.get("verified") is True and boot.get("source") == "isolated-init-observation",
             problems, "missing/untrusted bootstrap observation")
        for key, val in (("storage_id", b.get("storage_id")), ("coder_uuid", b.get("coder_uuid")),
                         ("pvc_uid", ready.get("pvc_uid")), ("volume_handle", ready.get("volume_handle")),
                         ("generation", b.get("generation"))):
            _req(boot.get(key) == val, problems, "bootstrap identity mismatch: " + key)
        files = boot.get("files") if isinstance(boot.get("files"), dict) else {}
        _req(files.get("path") == "files" and files.get("exists") is True and
             files.get("uid") == b.get("posix_uid") and files.get("gid") == b.get("posix_uid") and
             files.get("mode") in ("0700", 0o700, 448), problems, "bootstrap files ownership/mode mismatch")
        lf = boot.get("lost_found") if isinstance(boot.get("lost_found"), dict) else {}
        _req(lf.get("path") == "lost+found" and lf.get("is_dir") is True and lf.get("is_symlink") is False,
             problems, "bootstrap lost+found missing/unsafe")
        _req(boot.get("no_symlinks") is True, problems, "bootstrap symlink evidence")
    if problems:
        return {"publishable": False, "ready": None, "policy_observation": None, "problems": problems}
    flat = {"storage_id": ready.get("storage_id"), "coder_uuid": b.get("coder_uuid"),
            "namespace": obj["namespace"], "claim": obj["claim"], "posix_uid": ready.get("posix_uid"),
            "capacity_bytes": ready.get("capacity_bytes"), "generation": ready.get("generation"),
            "pvc_uid": ready.get("pvc_uid"), "volume_handle": ready.get("volume_handle")}
    return {"publishable": True, "ready": ready_record, "policy_observation": flat, "problems": []}

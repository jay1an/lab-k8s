"""Strict local verifier: explicit verified evidence and exact candidate structure required."""
from __future__ import annotations
try:
    from . import contract
except ImportError:
    import contract

REQUIRED = ("nas_export", "identity_probe", "node_scope", "network", "quota", "full_disk", "backup_restore", "single_user_delete")
HEX = set("0123456789abcdef")
def is_hash(v):
    return isinstance(v, str) and len(v) == 64 and set(v) <= HEX

def _strict_candidate(candidate):
    if not isinstance(candidate, dict) or candidate.get("schema") != 1:
        raise contract.ExchangeError("candidate schema invalid")
    if type(candidate.get("enabled")) is not bool:
        raise contract.ExchangeError("candidate enabled invalid")
    objects = candidate.get("objects")
    if not isinstance(objects, list) or not objects:
        raise contract.ExchangeError("candidate objects missing")
    bindings = [o.get("binding") for o in objects if isinstance(o, dict)]
    contract.validate_bindings(bindings)
    if len(bindings) != len(objects):
        raise contract.ExchangeError("invalid candidate object")
    server = candidate.get("server")
    if not server:
        # server is derivable from the PV, but every PV must match one exact value
        servers = {o["pv"]["spec"]["nfs"]["server"] for o in objects}
        if len(servers) != 1:
            raise contract.ExchangeError("ambiguous NAS server")
        server = next(iter(servers))
    clients = candidate.get("clients")
    storage_values = {o["pv"]["spec"]["capacity"]["storage"] for o in objects}
    if len(storage_values) != 1:
        raise contract.ExchangeError("ambiguous storage")
    expected = contract.candidate(bindings, server, candidate.get("exportRoot", "/exports/exchange"),
                                  None, clients, next(iter(storage_values)), candidate["enabled"])
    expected_by_id = {o["binding"]["storage_id"]: o for o in expected["objects"]}
    for obj in objects:
        sid = obj["binding"]["storage_id"]
        if expected_by_id.get(sid) != obj:
            raise contract.ExchangeError("PV/PVC/claimRef/namespace/Retain differs for " + sid)
        if not obj["binding"]["enabled"]:
            raise contract.ExchangeError("disabled binding cannot be in enabled candidate")
        if obj["binding"]["generation"] != int(obj["pv"]["metadata"]["annotations"]["lab.apple1ab.site/generation"]):
            raise contract.ExchangeError("generation annotation mismatch")
    return True

def verify(candidate, evidence):
    checks = {}
    ok = True
    if not isinstance(candidate, dict):
        checks["candidate"] = "failed: candidate must be an object"
        return {"publishable": False, "featureEnabled": False, "checks": checks}
    if not candidate.get("enabled"):
        checks["feature_enabled"] = "unverified"
        ok = False
    try:
        _strict_candidate(candidate)
        checks["candidate"] = "verified"
    except Exception as exc:
        checks["candidate"] = "failed: " + str(exc)[:200]
        ok = False
    objects = candidate.get("objects") if isinstance(candidate.get("objects"), list) else []
    safe_objects = [o for o in objects if isinstance(o, dict) and isinstance(o.get("binding"), dict)]
    evidence = evidence if isinstance(evidence, dict) else {}
    for name in REQUIRED:
        try:
            item = evidence.get(name)
            if not isinstance(item, dict):
                checks[name] = "unverified"; ok = False; continue
            status = item.get("status")
            if status != "verified":
                checks[name] = "unverified" if status == "unverified" else "failed"
                ok = False; continue
            missing = []
            if name == "nas_export":
                for key in ("server", "paths", "root_squash", "uid_preserved", "clients"):
                    if key not in item: missing.append(key)
                server_expected = safe_objects[0]["pv"]["spec"]["nfs"]["server"] if safe_objects else None
                if item.get("server") != server_expected: missing.append("server_mismatch")
                paths = [o["pv"]["spec"]["nfs"]["path"] for o in safe_objects]
                if item.get("paths") != paths or not paths: missing.append("path_mismatch")
                if item.get("clients") != candidate.get("clients"): missing.append("clients_mismatch")
                if item.get("root_squash") is not True or item.get("uid_preserved") is not True: missing.append("nas_flags")
            elif name == "identity_probe":
                for key in ("uid_a", "uid_b", "own_read", "own_write", "cross_read_denied", "cross_write_denied", "root_denied"):
                    if key not in item: missing.append(key)
                uids = [o["binding"]["posix_uid"] for o in safe_objects]
                if not uids or sorted([item.get("uid_a"), item.get("uid_b")]) != sorted(uids) or item.get("uid_a") == item.get("uid_b"): missing.append("uid_mismatch")
                if not all(type(item.get(k)) is bool and item.get(k) is True for k in ("own_read", "own_write", "cross_read_denied", "cross_write_denied", "root_denied")): missing.append("identity_flags")
            elif name == "node_scope":
                if item.get("allowed_nodes") != candidate.get("clients") or item.get("other_nodes_denied") is not True: missing.append("node_scope_mismatch")
            elif name == "network":
                for key in ("workspace_direct_111", "workspace_direct_2049", "policy_enforced"):
                    if key not in item: missing.append(key)
                if any(item.get(k) not in ("timeout", "denied", "blocked") for k in ("workspace_direct_111", "workspace_direct_2049")) or item.get("policy_enforced") is not True: missing.append("network_flags")
            elif name == "quota":
                for key in ("limit_bytes", "observed_limit", "over_limit_error"):
                    if key not in item: missing.append(key)
                if type(item.get("limit_bytes")) is not int or type(item.get("observed_limit")) is not int or item.get("limit_bytes") != item.get("observed_limit") or item.get("over_limit_error") not in ("EDQUOT", "Disk quota exceeded"): missing.append("quota_flags")
            elif name == "full_disk":
                if item.get("write_error") != "ENOSPC" or item.get("partial_absent") is not True: missing.append("full_flags")
            elif name == "backup_restore":
                for key in ("backup_digest", "restore_digest", "wrong_person_denied", "overwrite_denied"):
                    if key not in item: missing.append(key)
                if not is_hash(item.get("backup_digest")) or item.get("backup_digest") != item.get("restore_digest") or item.get("wrong_person_denied") is not True or item.get("overwrite_denied") is not True: missing.append("restore_flags")
            elif name == "single_user_delete":
                if item.get("other_user_delete_denied") is not True: missing.append("delete_flag")
            checks[name] = "verified" if not missing else "failed: " + ",".join(missing)
            if missing: ok = False
        except Exception as exc:
            checks[name] = "failed: " + str(exc)[:200]
            ok = False
    return {"publishable": bool(ok), "featureEnabled": bool(candidate.get("enabled")), "checks": checks}

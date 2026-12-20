"""Offline-testable backup/restore execution entry; default disabled, isolated targets only."""
from __future__ import annotations
import json, os, pathlib, stat, time, secrets
from datetime import datetime, timezone
try:
    from . import contract, vault as vault_mod, stop_evidence
except ImportError:
    import contract
    import vault as vault_mod
    import stop_evidence

def require(ok, msg):
    if not ok: raise contract.ExchangeError(msg)

def read_key(path):
    p = pathlib.Path(path)
    require(p.is_file() and not p.is_symlink(), "restricted key file missing or symlink")
    require(stat.S_IMODE(p.stat().st_mode) & 0o077 == 0, "key file must not be group/other accessible")
    raw = p.read_bytes()
    require(len(raw) == 32, "key file must contain exactly 32 bytes")
    return raw

TRUSTED_COLLECTORS = ("coordinator", "lab-control", "lab-ops", "admin-console")

def new_snapshot_id():
    return "daily-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + secrets.token_hex(4)

def backup_once(binding, volume_root, snapshot, root, key_file, state_evidence, enabled=False, anchor=None):
    contract.validate_binding(binding)
    require(enabled is True, "backup entry is disabled by default")
    if snapshot is None or snapshot == "":
        snapshot = new_snapshot_id()
        while (pathlib.Path(root) / binding["storage_id"] / (snapshot + ".bundle")).exists():
            snapshot = new_snapshot_id()
    volume_root = pathlib.Path(volume_root)
    files = volume_root / "files"
    require(files.is_dir() and not files.is_symlink(), "only the verified files subdirectory may be backed up")
    require(files.resolve() == (volume_root.resolve() / "files"), "files path must not escape the volume")
    stop_evidence.validate(state_evidence, binding, files, anchor)
    try:
        result = vault_mod.Vault(root, read_key(key_file)).backup(
            binding, files, snapshot, state_evidence["state"], allow_disabled=(binding["enabled"] is False))
    except PermissionError:
        raise stop_evidence.StopEvidenceError("source permission read failure")
    return {"executed": True, "source": str(files), "snapshot": snapshot, "verified": result["verified"],
            "files": result["files"], "bytes": result["bytes"], "collector": state_evidence["collector"]}

def validate_single_account_config(config):
    """Validate the default-off single-account configuration shape; never launches anything."""
    require(isinstance(config, dict), "single-account config object required")
    require(type(config.get("enabled")) is bool, "config enabled must be boolean")
    contract.validate_binding(config.get("binding"))
    for key in ("backup_root", "key_file", "volume_root", "state_file"):
        require(isinstance(config.get(key), str) and config[key], "config missing " + key)
    require(isinstance(config.get("anchor_file"), str) and config["anchor_file"] or isinstance(config.get("anchor"), dict),
            "single-account config needs independent anchor/anchor_file")
    if isinstance(config.get("anchor"), dict):
        stop_evidence.validate_anchor(config["anchor"], config["binding"])
    require("bindings" not in config, "only one binding is permitted")
    return config

def backup_status(root, storage_id, key_file, now=None, max_age_hours=30):
    """Last success and 30h alert; read-only, does not trigger backup or stop anything."""
    v = vault_mod.Vault(root, read_key(key_file))
    status = v.status(storage_id, now=now.timestamp() if hasattr(now, "timestamp") else now)
    stale = status.get("stale") or not status.get("verified")
    return {"storage_id": storage_id, "verified": bool(status.get("verified")),
            "last_success_at": status.get("last_success_at"), "age_hours": status.get("age_hours"),
            "retained": status.get("retained", 0), "alert": bool(stale),
            "alert_after_hours": max_age_hours,
            "reason": status.get("reason") or ("" if not stale else "no success within alert window")}

def restore_isolated(binding, snapshot, root, key_file, target, original_volume, explicit=False, authorized=False, anchor=None):
    stop_evidence.validate_anchor(anchor, binding)
    if binding["enabled"] is False:
        require(explicit is True and authorized is True, "disabled/revoked retained restore requires explicit current authorization")
    target = pathlib.Path(target); original = pathlib.Path(original_volume)
    require(target.resolve() != original.resolve() and original.resolve() not in target.resolve().parents,
            "restore target must be outside the original volume")
    require(not target.exists() and not target.is_symlink(), "restore target must be new and empty")
    result = vault_mod.Vault(root, read_key(key_file)).restore(binding, snapshot, target, explicit, authorized,
                                                           allow_disabled=(binding["enabled"] is False))
    # read back every restored file and compare to the encrypted manifest's authenticated digest
    v = vault_mod.Vault(root, read_key(key_file))
    bundle = v._bundle(binding["storage_id"], snapshot)
    manifest = v._manifest(bundle)
    for row in manifest["files"]:
        p = target / row["path"]
        require(p.is_file() and not p.is_symlink(), "restored file missing/symlink")
        require(pathlib.Path(p).resolve().is_relative_to(target.resolve()) and
                __import__("hashlib").sha256(p.read_bytes()).hexdigest() == row["sha256"], "restored content digest mismatch")
    return {"target": str(target), "original_volume": str(original), "verified": True,
            "files": result["files"], "bytes": result["bytes"]}

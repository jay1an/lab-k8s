"""Offline-testable backup/restore execution entry; default disabled, isolated targets only."""
from __future__ import annotations
import json, os, pathlib, stat, time, secrets
from datetime import datetime, timezone
try:
    from . import contract, vault as vault_mod
except ImportError:
    import contract
    import vault as vault_mod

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

def validate_state_evidence(state_evidence, binding):
    require(isinstance(state_evidence, dict), "state evidence object required")
    require(state_evidence.get("verified") is True and state_evidence.get("state") in ("stopped", "snapshot"),
            "verified stopped/snapshot state evidence required")
    require(state_evidence.get("collector") in TRUSTED_COLLECTORS, "trusted on-site collector required")
    for field in ("storage_id", "coder_uuid", "nc_uid", "posix_uid", "generation"):
        require(field in state_evidence, "state evidence missing " + field)
        require(state_evidence.get(field) == binding.get(field), "state evidence differs: " + field)
    return state_evidence

def backup_once(binding, volume_root, snapshot, root, key_file, state_evidence, enabled=False):
    contract.validate_binding(binding)
    require(enabled is True, "backup entry is disabled by default")
    validate_state_evidence(state_evidence, binding)
    if snapshot is None or snapshot == "":
        snapshot = new_snapshot_id()
        while (pathlib.Path(root) / binding["storage_id"] / (snapshot + ".bundle")).exists():
            snapshot = new_snapshot_id()
    volume_root = pathlib.Path(volume_root)
    files = volume_root / "files"
    require(files.is_dir() and not files.is_symlink(), "only the verified files subdirectory may be backed up")
    require(files.resolve() == (volume_root.resolve() / "files"), "files path must not escape the volume")
    result = vault_mod.Vault(root, read_key(key_file)).backup(binding, files, snapshot, state_evidence["state"])
    return {"executed": True, "source": str(files), "snapshot": snapshot, "verified": result["verified"],
            "files": result["files"], "bytes": result["bytes"], "collector": state_evidence["collector"]}

def restore_isolated(binding, snapshot, root, key_file, target, original_volume, explicit=False, authorized=False):
    target = pathlib.Path(target); original = pathlib.Path(original_volume)
    require(target.resolve() != original.resolve() and original.resolve() not in target.resolve().parents,
            "restore target must be outside the original volume")
    require(not target.exists() and not target.is_symlink(), "restore target must be new and empty")
    result = vault_mod.Vault(root, read_key(key_file)).restore(binding, snapshot, target, explicit, authorized)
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

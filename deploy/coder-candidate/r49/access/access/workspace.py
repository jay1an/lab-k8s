"""Offline workspace mount plan and explicit fallback transfer plan."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from .contract import Binding
from .store import ExchangeSession, UnsafePathError

DEFAULT_EXCHANGE_ENABLED = False


def claim_for(binding: Binding) -> str:
    binding.validate()
    return "exchange-" + binding.storage_id


def workspace_plan(binding: Binding, *, owner_coder_uuid: str | None = None,
                   claim: str | None = None, isolated_available: bool = True,
                   mount_path: str = "/exchange", enabled: bool = DEFAULT_EXCHANGE_ENABLED) -> dict:
    """Return a server-rendered plan, never an emptyDir fallback.

    The claim is derived from the immutable storage binding; a caller-supplied
    claim is only accepted if it is exactly that pre-bound claim. When isolated
    mounting is unavailable, the plan explicitly falls back to import/export.
    """
    if not enabled:
        return {"mode": "disabled", "mounts": [], "empty_dir": False}
    binding.validate()
    if owner_coder_uuid is None or owner_coder_uuid != binding.coder_uuid:
        raise PermissionError("workspace owner does not match binding")
    if not binding.enabled:
        raise PermissionError("exchange binding is disabled")
    expected = claim_for(binding)
    if claim is not None and claim != expected:
        raise ValueError("workspace may only reference its pre-bound exchange claim")
    if mount_path != "/exchange":
        raise ValueError("exchange may only mount at /exchange")
    if not isolated_available:
        return {
            "mode": "import_export",
            "mounts": [],
            "operations": ["export", "import"],
            "empty_dir": False,
            "note": "isolated mount unavailable; use explicit authorised import/export",
        }
    return {
        "mode": "mount",
        "mounts": [{
            "name": "exchange",
            "path": "/exchange",
            "name_kind": "persistentVolumeClaim",
            "claim": expected,
            "claim_prebound": True,
            "empty_dir": False,
            "read_only": False,
        }],
        "run_as_user": binding.posix_uid,
        "cgroup_uid": binding.posix_uid,
        "generation": binding.generation,
        "storage_id": binding.storage_id,
        "empty_dir": False,
    }


class ExplicitTransfer:
    """Fallback when isolated mounting/WebDAV cannot be guaranteed.

    Only explicitly selected regular files are copied; symlinks and hidden
    incomplete files are rejected. No /exchange mount is implied.
    """
    def __init__(self, session: ExchangeSession, local_root: str | Path):
        self.session = session
        self.root = Path(local_root)
        self.root.mkdir(parents=True, exist_ok=True)
        if self.root.is_symlink():
            raise UnsafePathError("transfer root is a symlink")

    def _confined(self, path: str | Path) -> Path:
        raw = Path(path)
        if raw.is_absolute():
            target = raw
        else:
            target = self.root / raw
        # Reject a symlink in any existing component, including dangling targets.
        root = self.root.resolve(strict=True)
        cur = Path(self.root)
        try:
            rel = target.relative_to(self.root)
        except ValueError:
            raise PermissionError("transfer path is outside the authorised directory")
        for part in rel.parts:
            cur = cur / part
            if cur.is_symlink():
                raise UnsafePathError("symlink is not allowed in transfer path")
        resolved = target.resolve(strict=False)
        if resolved != root and root not in resolved.parents:
            raise PermissionError("transfer path escapes the authorised directory")
        return target

    def export(self, destination: str | Path, selected: list[str] | None = None) -> list[str]:
        if selected is None:
            raise ValueError("explicit file selection is required for export")
        dest = self._confined(destination)
        dest.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink():
            raise UnsafePathError("export destination is a symlink")
        files = self.session.list()
        if selected is not None:
            want = set(selected)
            for name in want:
                if not isinstance(name, str) or name.startswith("/") or any(part in ("", ".", "..", "\\") for part in name.split("/")):
                    raise UnsafePathError("unsafe selected export path")
            files = [f for f in files if f.path in want]
        written = []
        for item in files:
            target = dest / item.path
            if any(part in ("", ".", "..") for part in Path(item.path).parts):
                raise UnsafePathError("unsafe transfer path")
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and (target.is_symlink() or not target.is_file()):
                raise UnsafePathError("export target is unsafe")
            data = self.session.read(item.path)
            if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() != item.sha256:
                raise FileExistsError("export target conflict: " + item.path)
            target.write_bytes(data)
            written.append(item.path)
        return written

    def import_from(self, source: str | Path, selected: list[str] | None = None) -> list[str]:
        if selected is None:
            raise ValueError("explicit file selection is required for import")
        src = self._confined(source)
        if not src.is_dir() or src.is_symlink():
            raise UnsafePathError("import source must be a real directory")
        want = set(selected) if selected is not None else None
        written = []
        for current, dirs, files in os.walk(src, followlinks=False):
            for name in list(dirs) + list(files):
                full = Path(current) / name
                if full.is_symlink():
                    raise UnsafePathError("import refuses symlinks")
                if name.startswith(".upload-"):
                    raise UnsafePathError("import refuses incomplete files")
                if name in dirs or not full.is_file():
                    continue
                rel = full.relative_to(src).as_posix()
                if want is not None and rel not in want:
                    continue
                self.session.write(rel, full.read_bytes())
                written.append(rel)
        return written

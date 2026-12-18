"""Private exchange directory with path, symlink, atomic-upload and revocation guards."""
from __future__ import annotations

import dataclasses
import hashlib
import os
import secrets
from pathlib import Path
from typing import Iterable

from .contract import AccessDenied, AccessSession, Binding, BindingRegistry, ContractError

TEMP_PREFIX = ".upload-"
TEMP_SUFFIX = ".part"


class UnsafePathError(ValueError):
    """A path escapes the bound root, is a symlink or is a special file."""


class ConflictError(FileExistsError):
    """A same-name file already exists with different content."""


class Disconnected(RuntimeError):
    """Simulated interrupted upload; only a hidden temporary file may exist."""


@dataclasses.dataclass(frozen=True)
class FileInfo:
    path: str
    size: int
    sha256: str

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class ExchangeSession:
    """One endpoint's view; it checks the current binding on every operation."""
    service: "ExchangeService"
    binding: Binding
    kind: str

    def list(self) -> list[FileInfo]:
        return self.service._list(self)

    def read(self, path: str) -> bytes:
        return self.service._read(self, path)

    def write(self, path: str, data: bytes, chunks: Iterable[bytes] | None = None,
              disconnect_after: int | None = None, expected_sha256: str | None = None) -> FileInfo:
        return self.service._write(self, path, data, chunks, disconnect_after, expected_sha256)

    def rename(self, source: str, target: str) -> None:
        self.service._rename(self, source, target)

    def delete(self, path: str) -> None:
        self.service._delete(self, path)

    def refresh(self) -> list[FileInfo]:
        return self.list()


class ExchangeStore:
    """Server-side per-storage directory root. Storage IDs are not names."""
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.root.is_symlink() or not self.root.is_dir():
            raise UnsafePathError("exchange root is not a real directory")

    def storage_root(self, storage_id: str, *, create: bool = True) -> Path:
        if not isinstance(storage_id, str) or len(storage_id) != 32 or any(c not in "0123456789abcdef" for c in storage_id):
            raise UnsafePathError("invalid storage root identifier")
        path = self.root / storage_id
        if path.is_symlink():
            raise UnsafePathError("storage root is a symlink")
        if not path.exists() and create:
            try:
                path.mkdir(mode=0o700)
            except FileExistsError:
                pass
            if path.is_symlink():
                raise UnsafePathError("storage root is a symlink")
        if path.exists() and not path.is_dir():
            raise UnsafePathError("storage root is not a directory")
        return path

    @staticmethod
    def _parts(relative: str) -> tuple[str, ...]:
        if not isinstance(relative, str) or relative == "" or "\x00" in relative or "\\" in relative:
            raise UnsafePathError("invalid exchange path")
        if relative.startswith("/") or relative.endswith("/"):
            raise UnsafePathError("exchange path must be relative")
        parts = tuple(relative.split("/"))
        if any(p in ("", ".", "..") for p in parts):
            raise UnsafePathError("dot segments are not allowed")
        if any(p.startswith(TEMP_PREFIX) for p in parts):
            raise UnsafePathError("upload temporary names are reserved")
        return parts

    def resolve(self, storage_id: str, relative: str) -> tuple[Path, tuple[str, ...]]:
        parts = self._parts(relative)
        base = self.storage_root(storage_id)
        cur = base
        for part in parts:
            cur = cur / part
            if cur.exists() and cur.is_symlink():
                raise UnsafePathError("symlinks are not allowed")
            if cur.exists() and not (cur.is_file() or cur.is_dir()):
                raise UnsafePathError("special files are not allowed")
        return cur, parts

    def ensure_parent(self, storage_id: str, parts: tuple[str, ...]) -> Path:
        base = self.storage_root(storage_id)
        if base.is_symlink():
            raise UnsafePathError("storage root is a symlink")
        cur = base
        for part in parts[:-1]:
            cur = cur / part
            if cur.exists() and cur.is_symlink():
                raise UnsafePathError("symlinks are not allowed")
            if cur.exists() and not cur.is_dir():
                raise UnsafePathError("parent is not a directory")
            if not cur.exists():
                try:
                    cur.mkdir(mode=0o700)
                except FileExistsError:
                    pass
                if cur.is_symlink() or not cur.is_dir():
                    raise UnsafePathError("parent creation conflicted")
        return cur / parts[-1]

    def list_files(self, storage_id: str) -> list[FileInfo]:
        base = self.storage_root(storage_id)
        out: list[FileInfo] = []
        for current, dirs, files in os.walk(base, followlinks=False):
            # Explicitly inspect symlink directories too (os.walk will not follow them).
            for name in list(dirs) + list(files):
                full = Path(current) / name
                if full.is_symlink():
                    raise UnsafePathError("symlink present in exchange tree")
                if name.startswith(TEMP_PREFIX):
                    if full.is_dir():
                        raise UnsafePathError("upload temporary directory is not allowed")
                    continue
                if name in dirs:
                    continue
                if not full.is_file():
                    raise UnsafePathError("special file present in exchange tree")
                rel = full.relative_to(base).as_posix()
                data = full.read_bytes()
                out.append(FileInfo(rel, len(data), hashlib.sha256(data).hexdigest()))
        return sorted(out, key=lambda item: item.path)


class ExchangeService:
    """Authorizes current bindings and exposes one shared store to both endpoints."""
    def __init__(self, registry: BindingRegistry, store: ExchangeStore):
        self.registry = registry
        self.store = store

    def workspace_session(self, coder_uuid: str) -> ExchangeSession:
        binding = self.registry.for_coder(coder_uuid)
        if binding is None or not binding.enabled:
            raise AccessDenied("no enabled exchange binding for Coder user")
        return ExchangeSession(self, binding, "workspace")

    def nextcloud_session(self, nc_uid: str) -> ExchangeSession:
        binding = self.registry.for_nc(nc_uid)
        if binding is None or not binding.enabled:
            raise AccessDenied("no enabled exchange binding for Nextcloud user")
        return ExchangeSession(self, binding, "nextcloud")

    def _authorize(self, session: ExchangeSession) -> Binding:
        current = self.registry.get(session.binding.storage_id)
        if current is None or not current.enabled or current.generation != session.binding.generation:
            raise AccessDenied("exchange binding was revoked or replaced")
        if current != session.binding:
            raise AccessDenied("exchange binding changed")
        # Workspace must still be the same Coder owner; Nextcloud the same nc_uid.
        if session.kind == "workspace" and current.coder_uuid != session.binding.coder_uuid:
            raise AccessDenied("workspace owner mismatch")
        return current

    def _storage(self, session: ExchangeSession) -> str:
        return self._authorize(session).storage_id

    def _list(self, session: ExchangeSession) -> list[FileInfo]:
        return self.store.list_files(self._storage(session))

    def _read(self, session: ExchangeSession, path: str) -> bytes:
        sid = self._storage(session)
        target, _ = self.store.resolve(sid, path)
        if not target.exists() or not target.is_file() or target.is_symlink():
            raise FileNotFoundError(path)
        return target.read_bytes()

    @staticmethod
    def _write_all(fd: int, data: bytes) -> None:
        view = memoryview(data)
        while view:
            n = os.write(fd, view)
            if n <= 0:
                raise OSError("short write")
            view = view[n:]

    @staticmethod
    def _publish_no_replace(temp: Path, target: Path, data: bytes) -> None:
        """Publish with an atomic EEXIST guard; never replace a concurrently created target."""
        try:
            os.link(temp, target)
        except FileExistsError:
            if target.is_symlink() or not target.is_file():
                raise UnsafePathError("target is not a regular file")
            if target.read_bytes() != data:
                raise ConflictError("same-name content differs; original preserved")
            return
        os.unlink(temp)

    def _write(self, session: ExchangeSession, path: str, data: bytes,
               chunks: Iterable[bytes] | None = None, disconnect_after: int | None = None,
               expected_sha256: str | None = None) -> FileInfo:
        sid = self._storage(session)
        parts = self.store._parts(path)
        target = self.store.ensure_parent(sid, parts)
        if expected_sha256 is not None:
            expected_sha256 = expected_sha256.lower()
            if len(expected_sha256) != 64 or any(c not in "0123456789abcdef" for c in expected_sha256):
                raise ValueError("expected_sha256 must be 64 lowercase hex characters")
            if hashlib.sha256(data).hexdigest() != expected_sha256:
                raise ValueError("expected_sha256 does not match the declared data")
        if target.exists():
            if target.is_symlink() or not target.is_file():
                raise UnsafePathError("target is not a regular file")
            if target.read_bytes() != data:
                raise ConflictError("same-name content differs; original preserved")
            digest = hashlib.sha256(data).hexdigest()
            if expected_sha256 is not None and digest != expected_sha256:
                raise ValueError("expected_sha256 mismatch")
            return FileInfo(path, len(data), digest)
        temp = target.parent / (TEMP_PREFIX + secrets.token_hex(8) + TEMP_SUFFIX)
        fd = None
        digest = hashlib.sha256()
        written = 0
        try:
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            for chunk in (chunks if chunks is not None else [data]):
                self._storage(session)  # re-check authorization during a long upload
                if disconnect_after is not None and written >= disconnect_after:
                    raise Disconnected("simulated link drop before completion")
                if disconnect_after is not None:
                    chunk = chunk[:max(0, disconnect_after - written)]
                self._write_all(fd, chunk)
                digest.update(chunk)
                written += len(chunk)
                if disconnect_after is not None and written >= disconnect_after and written < len(data):
                    raise Disconnected("simulated link drop before completion")
            self._storage(session)  # revoked while writing must not publish
            if written != len(data):
                raise ValueError("upload chunks do not match declared data length")
            if digest.hexdigest() != hashlib.sha256(data).hexdigest():
                raise ValueError("upload summary does not match declared data")
            if expected_sha256 is not None and digest.hexdigest() != expected_sha256:
                raise ValueError("expected_sha256 mismatch")
            os.fsync(fd)
            os.close(fd)
            fd = None
            self._storage(session)  # final check before atomic publish
            self._publish_no_replace(temp, target, data)
            return FileInfo(path, len(data), digest.hexdigest())
        finally:
            if fd is not None:
                os.close(fd)
            if temp.exists():
                temp.unlink()

    def _rename(self, session: ExchangeSession, source: str, target_path: str) -> None:
        sid = self._storage(session)
        source_file, _ = self.store.resolve(sid, source)
        if not source_file.exists() or not source_file.is_file() or source_file.is_symlink():
            raise FileNotFoundError(source)
        target_file = self.store.ensure_parent(sid, self.store._parts(target_path))
        if target_file.exists():
            raise ConflictError("rename target exists; original preserved")
        try:
            os.link(source_file, target_file)
        except FileExistsError:
            raise ConflictError("rename target exists; original preserved")
        os.unlink(source_file)

    def _delete(self, session: ExchangeSession, path: str) -> None:
        sid = self._storage(session)
        target, _ = self.store.resolve(sid, path)
        if target.is_symlink():
            raise UnsafePathError("symlinks cannot be deleted through the exchange")
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(path)
        os.unlink(target)

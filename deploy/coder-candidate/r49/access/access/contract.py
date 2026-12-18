"""Shared synthetic binding contract and fail-closed identity checks."""
from __future__ import annotations

import dataclasses
import re
import secrets
from typing import Iterable

STORAGE_ID_RE = re.compile(r"^[0-9a-f]{32}$")
CODER_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
NC_UID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class ContractError(ValueError):
    """Binding shape or identity is not acceptable."""


class AccessDenied(PermissionError):
    """The session binding is missing, disabled, stale or cross-user."""


@dataclasses.dataclass(frozen=True)
class Binding:
    """One pre-bound exchange identity. All fields are server-side records."""
    storage_id: str
    coder_uuid: str
    nc_uid: str
    posix_uid: int
    enabled: bool = True
    generation: int = 1

    def validate(self) -> "Binding":
        if not isinstance(self.storage_id, str) or not STORAGE_ID_RE.fullmatch(self.storage_id):
            raise ContractError("storage_id must be 32 lowercase hexadecimal characters")
        if not isinstance(self.coder_uuid, str) or not CODER_UUID_RE.fullmatch(self.coder_uuid):
            raise ContractError("coder_uuid must be a canonical lowercase UUID")
        if not isinstance(self.nc_uid, str) or not NC_UID_RE.fullmatch(self.nc_uid):
            raise ContractError("nc_uid is not a valid synthetic Nextcloud UID")
        if isinstance(self.posix_uid, bool) or not isinstance(self.posix_uid, int) or self.posix_uid < 1000 or self.posix_uid > 2147483646:
            raise ContractError("posix_uid must be in 1000..2147483646")
        if not isinstance(self.enabled, bool):
            raise ContractError("enabled must be boolean")
        if isinstance(self.generation, bool) or not isinstance(self.generation, int) or self.generation < 1:
            raise ContractError("generation must be a positive integer")
        return self

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclasses.dataclass(frozen=True)
class AccessSession:
    """A session holds the binding generation that was granted; it is not a capability token."""
    kind: str
    binding: Binding


class BindingRegistry:
    """In-memory server-side registry. No browser name/UID fields are accepted."""
    def __init__(self, bindings: Iterable[Binding]):
        self._by_storage: dict[str, Binding] = {}
        self._by_coder: dict[str, str] = {}
        self._by_nc: dict[str, str] = {}
        self._by_posix: dict[int, str] = {}
        for binding in bindings:
            self.add(binding)

    def add(self, binding: Binding) -> None:
        binding.validate()
        if binding.storage_id in self._by_storage:
            raise ContractError("duplicate storage_id")
        if binding.coder_uuid in self._by_coder:
            raise ContractError("duplicate coder_uuid")
        if binding.nc_uid in self._by_nc:
            raise ContractError("duplicate nc_uid")
        if binding.posix_uid in self._by_posix:
            raise ContractError("duplicate posix_uid")
        self._by_storage[binding.storage_id] = binding
        self._by_coder[binding.coder_uuid] = binding.storage_id
        self._by_nc[binding.nc_uid] = binding.storage_id
        self._by_posix[binding.posix_uid] = binding.storage_id

    def get(self, storage_id: str) -> Binding | None:
        return self._by_storage.get(storage_id)

    def for_coder(self, coder_uuid: str) -> Binding | None:
        sid = self._by_coder.get(coder_uuid)
        return self._by_storage.get(sid) if sid else None

    def for_nc(self, nc_uid: str) -> Binding | None:
        sid = self._by_nc.get(nc_uid)
        return self._by_storage.get(sid) if sid else None

    def replace(self, binding: Binding) -> Binding:
        """Admin-side update; caller must supply a new generation for revocation/rotation."""
        binding.validate()
        old = self._by_storage.get(binding.storage_id)
        if old is None:
            raise ContractError("binding does not exist")
        if binding.generation <= old.generation:
            raise ContractError("replacement must advance generation")
        if binding.coder_uuid != old.coder_uuid or binding.nc_uid != old.nc_uid or binding.posix_uid != old.posix_uid:
            raise ContractError("identity fields are immutable; create a new storage binding")
        self._by_storage[binding.storage_id] = binding
        return binding

    def disable(self, storage_id: str) -> Binding:
        old = self._by_storage.get(storage_id)
        if old is None:
            raise ContractError("binding does not exist")
        return self.replace(dataclasses.replace(old, enabled=False, generation=old.generation + 1))

    def revoke(self, storage_id: str) -> Binding:
        """Revoke current sessions by advancing generation; the binding remains auditable."""
        return self.disable(storage_id)

    @staticmethod
    def new_storage_id() -> str:
        return secrets.token_hex(16)

    @staticmethod
    def synthetic_binding(coder_uuid: str, nc_uid: str, posix_uid: int) -> Binding:
        return Binding(BindingRegistry.new_storage_id(), coder_uuid, nc_uid, posix_uid, True, 1)

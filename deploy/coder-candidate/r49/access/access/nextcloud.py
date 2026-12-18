"""Server-authorized Nextcloud external-storage adapter for the exchange root."""
from __future__ import annotations

import dataclasses
from typing import Any

from .contract import AccessDenied, Binding
from .store import ExchangeService, ExchangeSession

DEFAULT_EXCHANGE_ENABLED = False


@dataclasses.dataclass(frozen=True)
class NextcloudStoragePlan:
    """Configuration for Nextcloud files_external; it carries only a secret ref."""
    name: str
    backend: str
    host: str
    root: str
    nc_uid: str
    credential_ref: str
    readonly: bool = False
    enable_sharing: bool = False
    filesystem_check_changes: int = 1
    generation: int = 1

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def external_storage_plan(binding: Binding, *, base_url: str, credential_ref: str,
                          root: str | None = None, enabled: bool = DEFAULT_EXCHANGE_ENABLED) -> dict:
    """Render a per-user WebDAV mount. Secrets stay in server configuration."""
    binding.validate()
    expected_root = "/" + binding.storage_id
    root_path = expected_root if root is None else root
    if not isinstance(root_path, str) or root_path != expected_root:
        raise ValueError("WebDAV root must be exactly the bound storage root")
    if not enabled:
        return {"mode": "disabled", "enable_sharing": False, "client_credentials": False}
    if not binding.enabled:
        raise PermissionError("exchange binding is disabled")
    if not base_url.lower().startswith(("http://", "https://")):
        raise ValueError("WebDAV base URL must be an internal HTTP(S) endpoint")
    if not credential_ref.strip():
        raise ValueError("server-side credential reference is required")
    plan = NextcloudStoragePlan(
        name="我的实验文件", backend="webdav", host=base_url.rstrip("/") + "/" + binding.nc_uid,
        root=root_path, nc_uid=binding.nc_uid, credential_ref=credential_ref,
        readonly=False, enable_sharing=False, filesystem_check_changes=1,
        generation=binding.generation,
    )
    result = plan.to_dict()
    # Make the security posture explicit for the OCC renderer and reviewer.
    result["auth_mechanism"] = "server-held"
    result["share_disabled"] = True
    result["client_credentials"] = False
    return result


class AdapterSession:
    """Session obtained through NextcloudAdapter; adapter disable revokes it permanently."""
    def __init__(self, adapter: "NextcloudAdapter", inner: ExchangeSession):
        self.adapter = adapter
        self.inner = inner
        self.epoch = adapter.epoch

    def _check(self) -> None:
        if not self.adapter.enabled or self.adapter.epoch != self.epoch:
            raise AccessDenied("Nextcloud exchange adapter is disabled or its session was revoked")

    def list(self):
        self._check(); return self.inner.list()

    def read(self, path):
        self._check(); return self.inner.read(path)

    def write(self, path, data, chunks=None, disconnect_after=None, expected_sha256=None):
        self._check(); return self.inner.write(path, data, chunks, disconnect_after, expected_sha256)

    def rename(self, source, target):
        self._check(); self.inner.rename(source, target)

    def delete(self, path):
        self._check(); self.inner.delete(path)

    def refresh(self):
        self._check(); return self.inner.refresh()


class NextcloudAdapter:
    """Adapter used by W2/Nextcloud in tests; never exposes server credentials."""
    def __init__(self, service: ExchangeService, *, base_url: str, credential_ref: str,
                 enabled: bool = DEFAULT_EXCHANGE_ENABLED):
        self.service = service
        self.base_url = base_url
        self.credential_ref = credential_ref
        self._enabled = bool(enabled)
        self._epoch = 0

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        value = bool(value)
        if self._enabled and not value:
            self._epoch += 1
        self._enabled = value

    @property
    def epoch(self) -> int:
        return self._epoch

    def session(self, nc_uid: str) -> AdapterSession:
        if not self.enabled:
            raise AccessDenied("Nextcloud exchange adapter is disabled")
        return AdapterSession(self, self.service.nextcloud_session(nc_uid))

    def mount_plan(self, nc_uid: str) -> dict:
        binding = self.service.registry.for_nc(nc_uid)
        if binding is None:
            raise PermissionError("no binding for Nextcloud account")
        return external_storage_plan(binding, base_url=self.base_url, credential_ref=self.credential_ref,
                                     enabled=self.enabled)

    def share(self, *_args: Any, **_kwargs: Any) -> None:
        raise PermissionError("exchange external storage has sharing disabled")

    def refresh(self, nc_uid: str) -> list[dict]:
        return [item.to_dict() for item in self.session(nc_uid).refresh()]

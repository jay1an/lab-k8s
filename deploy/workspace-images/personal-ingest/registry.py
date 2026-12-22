"""Allowlisted, anonymous, TLS-only OCI/Docker registry manifest reader.

No redirects, proxies, arbitrary URLs, private-network targets or credentials
are supported. Public registries requiring an authentication endpoint are
rejected rather than discovering that endpoint. Real registries are not used
by this repository's tests.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import pathlib
import re
import shutil
import socket
import ssl
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from imagecheck import Limits, NormalizedImage, ImageError, OCI_CONFIG, OCI_INDEX, OCI_MANIFEST, normalize_components

REF_RE = re.compile(
    r"^(?P<host>[A-Za-z0-9.-]+(?::\d+)?)/(?P<repo>[a-z0-9]+(?:[._-][a-z0-9]+)*(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*)"
    r"(?::(?P<tag>[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})|@(?P<digest>sha256:[0-9a-f]{64}))$"
)
MANIFEST_TYPES = (
    OCI_MANIFEST,
    OCI_INDEX,
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
)
DOCKER_LAYER_TYPES = {
    "application/vnd.docker.image.rootfs.diff.tar.gzip",
    "application/vnd.oci.image.layer.v1.tar+gzip",
    "application/vnd.oci.image.layer.v1.tar",
}


class RegistryError(Exception):
    def __init__(self, message: str, pinned_digest: str | None = None):
        super().__init__(message)
        self.message = message
        self.pinned_digest = pinned_digest


@dataclass
class Resolution:
    image: NormalizedImage
    pinned_digest: str
    manifest_digest: str


@dataclass
class Reference:
    host: str
    repository: str
    tag: str | None
    digest: str | None

    @property
    def full(self) -> str:
        return self.host + "/" + self.repository

    def requested(self) -> str:
        return self.digest if self.digest else self.tag


def parse_reference(reference: str, allowlist: list[str]) -> Reference:
    if not isinstance(reference, str) or len(reference) > 512:
        raise RegistryError("registry reference is invalid")
    match = REF_RE.fullmatch(reference)
    if not match:
        raise RegistryError("registry reference must be host/repository:tag or host/repository@sha256:digest")
    host, repository = match.group("host"), match.group("repo")
    tag, digest = match.group("tag"), match.group("digest")
    if not tag and not digest:
        raise RegistryError("registry reference needs a tag or digest")
    full = host + "/" + repository
    allowed = False
    for prefix in allowlist:
        prefix = prefix.rstrip("/")
        if prefix and (full == prefix or full.startswith(prefix + "/")):
            allowed = True
            break
    if not allowed:
        raise RegistryError("registry repository is not in the configured allowlist")
    return Reference(host=host, repository=repository, tag=tag, digest=digest)


def _is_private(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or
            ip.is_multicast or ip.is_unspecified)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RegistryError("registry redirect is not allowed")


class RegistryResolver:
    def __init__(self, allowlist: list[str], *, ca_file: str | None = None, allow_loopback: bool = False,
                 timeout: float = 10.0):
        self.allowlist = allowlist
        self.allow_loopback = allow_loopback
        self.timeout = timeout
        context = ssl.create_default_context(cafile=ca_file)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=context),
            NoRedirect(),
        )

    def _check_target(self, host: str, port: int) -> None:
        try:
            addresses = {item[4][0] for item in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
        except OSError:
            raise RegistryError("registry host cannot be resolved")
        if not addresses:
            raise RegistryError("registry host cannot be resolved")
        for address in addresses:
            if _is_private(address) and not (self.allow_loopback and ipaddress.ip_address(address).is_loopback):
                raise RegistryError("registry host resolves to a non-public address")

    def _open_response(self, reference: Reference, path: str, accept: str):
        hostname = reference.host.rsplit(":", 1)[0] if reference.host.count(":") == 1 else reference.host
        port = int(reference.host.rsplit(":", 1)[1]) if reference.host.count(":") == 1 else 443
        self._check_target(hostname, port)
        url = "https://" + reference.host + path
        request = urllib.request.Request(url, headers={
            "Accept": accept,
            "User-Agent": "lab-personal-ingest/1",
        })
        try:
            response = self.opener.open(request, timeout=self.timeout)
        except RegistryError:
            raise
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise RegistryError("registry authentication is not supported")
            if exc.code in (301, 302, 303, 307, 308):
                raise RegistryError("registry redirect is not allowed")
            if exc.code == 404:
                raise RegistryError("registry artifact not found")
            raise RegistryError("registry request failed")
        except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError):
            raise RegistryError("registry is unavailable")
        final = urllib.parse.urlsplit(response.geturl())
        if final.scheme != "https" or final.netloc.lower() != reference.host.lower():
            response.close()
            raise RegistryError("registry response left the allowlisted host")
        return response

    def _request(self, reference: Reference, path: str, accept: str, max_bytes: int) -> tuple[bytes, dict]:
        response = self._open_response(reference, path, accept)
        try:
            body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise RegistryError("registry response exceeds the supported size")
            headers = {key.lower(): value for key, value in response.headers.items()}
            return body, headers
        finally:
            response.close()

    def _manifest(self, reference: Reference, wanted: str) -> tuple[bytes, str, str]:
        body, headers = self._request(reference, f"/v2/{reference.repository}/manifests/{wanted}",
                                      ",".join(MANIFEST_TYPES), 8 * 1024 * 1024)
        digest = "sha256:" + hashlib.sha256(body).hexdigest()
        if wanted.startswith("sha256:") and digest != wanted:
            raise RegistryError("registry manifest digest mismatch")
        content_type = headers.get("content-type", "").split(";", 1)[0].strip()
        media_type = content_type
        try:
            parsed = json.loads(body)
            if isinstance(parsed, dict) and isinstance(parsed.get("mediaType"), str):
                media_type = parsed["mediaType"]
        except (ValueError, UnicodeDecodeError):
            raise RegistryError("registry manifest is not valid JSON")
        if media_type not in MANIFEST_TYPES:
            raise RegistryError("registry manifest media type is not supported")
        return body, digest, media_type

    def _blob(self, reference: Reference, descriptor: dict, work: pathlib.Path, index: int,
              limits: Limits, is_cancelled=None) -> pathlib.Path:
        if not isinstance(descriptor, dict):
            raise RegistryError("registry descriptor is invalid")
        digest, size = descriptor.get("digest"), descriptor.get("size")
        if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or not isinstance(size, int):
            raise RegistryError("registry descriptor is invalid")
        if size < 0 or size > limits.max_layer_bytes:
            raise RegistryError("registry blob exceeds the configured size limit")
        if is_cancelled and is_cancelled():
            raise RegistryError("cancelled")
        response = self._open_response(reference, f"/v2/{reference.repository}/blobs/{digest}", "*/*")
        path = work / f"blob-{index}"
        digest_hasher = hashlib.sha256()
        total = 0
        try:
            with path.open("wb") as out:
                while True:
                    if is_cancelled and is_cancelled():
                        raise RegistryError("cancelled")
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > size or total > limits.max_layer_bytes:
                        raise RegistryError("registry blob exceeds the declared or configured size")
                    digest_hasher.update(chunk)
                    out.write(chunk)
        finally:
            response.close()
        if total != size or "sha256:" + digest_hasher.hexdigest() != digest:
            path.unlink(missing_ok=True)
            raise RegistryError("registry blob digest or size mismatch")
        return path

    def resolve(self, reference_text: str, pinned_digest: str | None, work: pathlib.Path,
                limits: Limits, output: pathlib.Path | None = None,
                on_pin=None, is_cancelled=None) -> Resolution:
        if is_cancelled and is_cancelled():
            raise RegistryError("cancelled")
        reference = parse_reference(reference_text, self.allowlist)
        pin = pinned_digest
        if pin is not None and not re.fullmatch(r"sha256:[0-9a-f]{64}", pin):
            raise RegistryError("pinned registry digest is invalid")
        if pin is None:
            requested = reference.digest or reference.tag
            if not requested:
                raise RegistryError("registry reference has no tag or digest")
            top_body, top_digest, top_media = self._manifest(reference, requested)
            pin = top_digest
        else:
            top_body, top_digest, top_media = self._manifest(reference, pin)
        if on_pin is not None:
            on_pin(pin)
        if is_cancelled and is_cancelled():
            raise RegistryError("cancelled")
        try:
            return self._resolve_pinned(reference, top_body, top_digest, top_media, pin, work, limits, output,
                                        is_cancelled)
        except RegistryError as exc:
            raise RegistryError(exc.message, pin)

    def _resolve_pinned(self, reference: Reference, top_body: bytes, top_digest: str, top_media: str,
                        pin: str, work: pathlib.Path, limits: Limits,
                        output: pathlib.Path | None, is_cancelled=None) -> Resolution:
        try:
            top = json.loads(top_body)
        except (ValueError, UnicodeDecodeError):
            raise RegistryError("registry manifest is not valid JSON")
        if not isinstance(top, dict):
            raise RegistryError("registry manifest is invalid")
        is_index = top_media in (OCI_INDEX, "application/vnd.docker.distribution.manifest.list.v2+json") or \
            isinstance(top.get("manifests"), list)
        if is_index:
            manifests = top.get("manifests")
            if not isinstance(manifests, list):
                raise RegistryError("registry index is invalid", pinned_digest=pin)
            selected = []
            for descriptor in manifests:
                if not isinstance(descriptor, dict):
                    continue
                platform = descriptor.get("platform") or {}
                if platform.get("os") == "linux" and platform.get("architecture") == "amd64":
                    selected.append(descriptor)
            if len(selected) != 1:
                raise RegistryError("registry index must contain exactly one linux/amd64 image", pinned_digest=pin)
            manifest_digest = selected[0].get("digest")
            if not isinstance(manifest_digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", manifest_digest):
                raise RegistryError("registry index descriptor is invalid", pinned_digest=pin)
            if is_cancelled and is_cancelled():
                raise RegistryError("cancelled")
            manifest_body, actual_digest, manifest_media = self._manifest(reference, manifest_digest)
            if actual_digest != manifest_digest:
                raise RegistryError("registry manifest digest mismatch", pinned_digest=pin)
        else:
            manifest_body, manifest_digest, manifest_media = top_body, top_digest, top_media
        if manifest_media not in (OCI_MANIFEST, "application/vnd.docker.distribution.manifest.v2+json"):
            raise RegistryError("registry manifest is not a single image", pinned_digest=pin)
        try:
            manifest = json.loads(manifest_body)
        except (ValueError, UnicodeDecodeError):
            raise RegistryError("registry manifest is not valid JSON", pinned_digest=pin)
        if not isinstance(manifest, dict) or manifest.get("schemaVersion") != 2:
            raise RegistryError("registry manifest is unsupported", pinned_digest=pin)
        config_desc = manifest.get("config")
        layers = manifest.get("layers")
        if not isinstance(config_desc, dict) or not isinstance(layers, list) or not layers:
            raise RegistryError("registry manifest is missing config or layers", pinned_digest=pin)
        if config_desc.get("mediaType") not in (OCI_CONFIG, "application/vnd.docker.container.image.v1+json"):
            raise RegistryError("registry config media type is not supported", pinned_digest=pin)
        for descriptor in layers:
            if not isinstance(descriptor, dict) or descriptor.get("mediaType") not in DOCKER_LAYER_TYPES:
                raise RegistryError("registry layer media type is not supported", pinned_digest=pin)
        if len(layers) > limits.max_layers:
            raise RegistryError("registry image has too many layers", pinned_digest=pin)
        try:
            config_path = self._blob(reference, config_desc, work, 0, Limits(
                max_archive_bytes=limits.max_archive_bytes, max_manifest_bytes=limits.max_manifest_bytes,
                max_unpacked_bytes=limits.max_unpacked_bytes, max_layer_bytes=limits.max_manifest_bytes,
                max_files=limits.max_files, max_layers=limits.max_layers), is_cancelled)
            layer_paths = [self._blob(reference, descriptor, work, index + 1, limits, is_cancelled)
                           for index, descriptor in enumerate(layers)]
            image = normalize_components(config_path, layer_paths, work, limits, output)
        except ImageError as exc:
            raise RegistryError(exc.message, pinned_digest=pin)
        return Resolution(image=image, pinned_digest=pin, manifest_digest=manifest_digest)

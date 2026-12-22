"""Strict, non-executing validation and OCI normalization for tiny test images.

This module never extracts an image layer onto the host, never executes image
entrypoints, and never invokes a container runtime. Outer archive members are
handled as archive packaging; layer tar members are analyzed with container
rootfs semantics (symlinks and whiteouts are allowed, special devices and
escaping paths are not).
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import pathlib
import re
import shutil
import tarfile
import tempfile
from dataclasses import dataclass, field
from typing import Iterable

SHA_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
SENSITIVE_RE = re.compile(
    r"(^|_)(TOKEN|SECRET|PASSWORD|PASSWD|PRIVATE_KEY|API_KEY|ACCESS_KEY|CREDENTIAL|CREDENTIALS)(_|$)",
    re.IGNORECASE,
)
OCI_MANIFEST = "application/vnd.oci.image.manifest.v1+json"
OCI_INDEX = "application/vnd.oci.image.index.v1+json"
OCI_CONFIG = "application/vnd.oci.image.config.v1+json"
OCI_LAYER_TAR = "application/vnd.oci.image.layer.v1.tar"
OCI_LAYER_GZIP = "application/vnd.oci.image.layer.v1.tar+gzip"


class ImageError(Exception):
    """Safe, user-facing image failure reason; no host paths or payloads."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass
class Limits:
    max_archive_bytes: int = 1024 * 1024 * 1024
    max_manifest_bytes: int = 8 * 1024 * 1024
    max_unpacked_bytes: int = 4 * 1024 * 1024 * 1024
    max_layer_bytes: int = 2 * 1024 * 1024 * 1024
    max_files: int = 100000
    max_layers: int = 512


@dataclass
class NormalizedImage:
    archive_path: pathlib.Path
    digest: str
    checks: list[dict] = field(default_factory=list)
    jupyter: bool | None = None
    size_bytes: int = 0


def sha256_file(path: pathlib.Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            digest.update(chunk)
    return "sha256:" + digest.hexdigest(), size


def _json_bytes(path: pathlib.Path, limit: int) -> bytes:
    data = path.read_bytes()
    if len(data) > limit:
        raise ImageError("manifest or config exceeds the supported size")
    return data


def _json(data: bytes, message: str):
    try:
        value = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        raise ImageError(message)
    if not isinstance(value, (dict, list)):
        raise ImageError(message)
    return value


def _tar_path(name: str, *, outer: bool) -> str:
    if not isinstance(name, str) or not name or "\x00" in name or "\\" in name or name.startswith("/"):
        raise ImageError("unsafe archive path")
    parts = []
    for part in name.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ImageError("unsafe archive path")
        parts.append(part)
    if not parts:
        if name in (".", "./"):
            return "."
        raise ImageError("unsafe archive path")
    return "/".join(parts)


def _copy_member(src, dst: pathlib.Path, max_bytes: int, current_total: int) -> int:
    total = current_total
    with dst.open("wb") as out:
        while True:
            chunk = src.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ImageError("archive exceeds the unpacked resource limit")
            out.write(chunk)
    return total


def _extract_outer(archive: pathlib.Path, work: pathlib.Path, limits: Limits) -> dict[str, pathlib.Path]:
    try:
        tf = tarfile.open(archive, mode="r:")
    except (tarfile.TarError, OSError):
        raise ImageError("archive is not a readable tar")
    files: dict[str, pathlib.Path] = {}
    total = 0
    try:
        for index, member in enumerate(tf.getmembers()):
            name = _tar_path(member.name, outer=True)
            if name == ".":
                if member.isdir():
                    continue
                raise ImageError("archive contains an unsafe root file")
            if name in files:
                raise ImageError("archive contains ambiguous duplicate paths")
            if member.isdir():
                continue
            if not member.isreg():
                # Outer OCI/Docker packaging must not contain links or special files.
                raise ImageError("archive packaging contains an unsafe link or special file")
            if member.size < 0 or total + member.size > limits.max_archive_bytes:
                raise ImageError("archive exceeds the configured size limit")
            target = work / f"outer-{index}"
            source = tf.extractfile(member)
            if source is None:
                raise ImageError("archive member is unreadable")
            with source:
                total = _copy_member(source, target, limits.max_archive_bytes, total)
            files[name] = target
    finally:
        tf.close()
    if not files:
        raise ImageError("archive is empty")
    return files


def _require_blob(files: dict[str, pathlib.Path], descriptor: dict, limits: Limits, label: str) -> pathlib.Path:
    if not isinstance(descriptor, dict):
        raise ImageError(f"{label} descriptor is invalid")
    digest = descriptor.get("digest")
    size = descriptor.get("size")
    if not isinstance(digest, str) or not SHA_RE.fullmatch(digest) or not isinstance(size, int) or size < 0:
        raise ImageError(f"{label} descriptor is invalid")
    path = files.get("blobs/sha256/" + digest.split(":", 1)[1])
    if path is None:
        raise ImageError(f"{label} blob is missing")
    actual, actual_size = sha256_file(path)
    if actual != digest or actual_size != size:
        raise ImageError(f"{label} digest or size mismatch")
    if actual_size > limits.max_archive_bytes:
        raise ImageError(f"{label} exceeds the configured size limit")
    return path


def _check_descriptor(descriptor: dict) -> None:
    if not isinstance(descriptor, dict):
        raise ImageError("descriptor is invalid")
    digest = descriptor.get("digest")
    size = descriptor.get("size")
    if not isinstance(digest, str) or not SHA_RE.fullmatch(digest) or not isinstance(size, int) or size < 0:
        raise ImageError("descriptor is invalid")


def _detect_layer_media(path: pathlib.Path) -> str:
    with path.open("rb") as handle:
        magic = handle.read(2)
    if magic == b"\x1f\x8b":
        return OCI_LAYER_GZIP
    return OCI_LAYER_TAR


def _uncompressed_layer(path: pathlib.Path, work: pathlib.Path, limits: Limits, index: int) -> tuple[pathlib.Path, str]:
    with path.open("rb") as handle:
        magic = handle.read(2)
    if magic != b"\x1f\x8b":
        digest, size = sha256_file(path)
        if size > limits.max_layer_bytes:
            raise ImageError("layer exceeds the unpacked resource limit")
        return path, digest
    target = work / f"layer-{index}.tar"
    digest = hashlib.sha256()
    total = 0
    try:
        with gzip.open(path, "rb") as source, target.open("wb") as out:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > limits.max_layer_bytes:
                    raise ImageError("layer exceeds the unpacked resource limit")
                digest.update(chunk)
                out.write(chunk)
    except (OSError, EOFError, gzip.BadGzipFile):
        raise ImageError("layer compression is corrupt")
    return target, "sha256:" + digest.hexdigest()


def _normalize_link_target(link_name: str, target: str, *, hardlink: bool) -> str:
    """Resolve a tar link target lexically inside the virtual image root.

    Symlinks are relative to their parent directory unless absolute; hardlink
    names are archive-root relative (with an optional leading slash). No host
    path, cwd, or host symlink is consulted.
    """
    if target.startswith("/"):
        stack: list[str] = []
    elif hardlink:
        stack = []
    else:
        parent = link_name.rsplit("/", 1)[0] if "/" in link_name else ""
        stack = [part for part in parent.split("/") if part]
    for part in target.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not stack:
                raise ImageError("layer contains a dangerous hard link" if hardlink else "layer contains a dangerous symlink")
            stack.pop()
        else:
            stack.append(part)
    return "/".join(stack)


def _resolve_virtual(rootfs: dict[str, tuple[str, str]], path: str, *, require_file: bool = False) -> str | None:
    """Resolve a path through symlinks/hardlinks using only image-root data."""
    parts = [part for part in path.split("/") if part not in ("", ".")]
    prefix: list[str] = []
    index = 0
    links = 0
    seen_links: set[str] = set()
    while index < len(parts):
        part = parts[index]
        if part == "..":
            if not prefix:
                raise ImageError("layer link escapes the image root")
            prefix.pop()
            index += 1
            continue
        candidate = "/".join(prefix + [part])
        entry = rootfs.get(candidate)
        if entry is None:
            # Tar layers often omit explicit directory entries. A missing
            # intermediate component is still a virtual directory if a deeper
            # image-root entry exists; the final component must exist.
            if index == len(parts) - 1:
                return None
            prefix.append(part)
            index += 1
            continue
        kind, target = entry
        if kind in ("symlink", "hardlink"):
            links += 1
            if links > 40 or candidate in seen_links:
                raise ImageError("layer link cycle detected")
            seen_links.add(candidate)
            # Targets were normalized to an image-root path during layer
            # validation. Rebuild the remaining component stack from the root.
            parts = [item for item in target.split("/") if item] + parts[index + 1:]
            prefix = []
            index = 0
            continue
        prefix.append(part)
        index += 1
    resolved = "/".join(prefix)
    if not resolved:
        return None
    entry = rootfs.get(resolved)
    if entry is None:
        return None
    if require_file and entry[0] != "file":
        return None
    return resolved


def _validate_layer_tar(path: pathlib.Path, limits: Limits, total_before: int) -> tuple[list[tuple[str, str, str]], int]:
    try:
        tf = tarfile.open(path, mode="r:")
    except (tarfile.TarError, OSError):
        raise ImageError("layer is not a readable tar")
    entries: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    total = total_before
    try:
        for member in tf.getmembers():
            name = _tar_path(member.name, outer=False)
            if name == ".":
                if member.isdir():
                    continue
                raise ImageError("layer contains an unsafe root file")
            if name in seen:
                raise ImageError("layer contains ambiguous duplicate paths")
            seen.add(name)
            if member.isdir():
                entries.append((name, "dir", ""))
            elif member.isreg():
                if member.size < 0 or total + member.size > limits.max_unpacked_bytes:
                    raise ImageError("layer exceeds the unpacked resource limit")
                total += member.size
                entries.append((name, "file", ""))
            elif member.issym():
                target = member.linkname
                if not isinstance(target, str) or not target or "\x00" in target:
                    raise ImageError("layer contains a dangerous symlink")
                normalized = _normalize_link_target(name, target, hardlink=False)
                if not normalized:
                    raise ImageError("layer contains a dangerous symlink")
                entries.append((name, "symlink", normalized))
            elif member.islnk():
                target = member.linkname
                if not isinstance(target, str) or not target or "\x00" in target:
                    raise ImageError("layer contains a dangerous hard link")
                normalized = _normalize_link_target(name, target, hardlink=True)
                if not normalized:
                    raise ImageError("layer contains a dangerous hard link")
                entries.append((name, "hardlink", normalized))
            else:
                # Character/block devices, fifos, sockets and unknown types.
                raise ImageError("layer contains a special device or unsupported member")
            if len(entries) > limits.max_files:
                raise ImageError("layer exceeds the configured file count")
    finally:
        tf.close()
    return entries, total


def _apply_rootfs(rootfs: dict[str, tuple[str, str]], entries: list[tuple[str, str, str]]) -> None:
    for name, kind, target in entries:
        base = name.rsplit("/", 1)[-1]
        parent = name.rsplit("/", 1)[0] if "/" in name else ""
        if base == ".wh..wh..opq":
            prefix = parent + "/" if parent else ""
            for existing in list(rootfs):
                if existing.startswith(prefix):
                    rootfs.pop(existing, None)
            continue
        if base.startswith(".wh."):
            target = (parent + "/" if parent else "") + base[4:]
            for existing in list(rootfs):
                if existing == target or existing.startswith(target + "/"):
                    rootfs.pop(existing, None)
            continue
        rootfs[name] = (kind, target)


def _validate_config(config: dict, limits: Limits) -> tuple[list[str], dict]:
    if config.get("architecture") != "amd64" or config.get("os") != "linux":
        raise ImageError("image must be linux/amd64")
    rootfs = config.get("rootfs")
    if not isinstance(rootfs, dict) or rootfs.get("type") != "layers":
        raise ImageError("image config rootfs is invalid")
    diff_ids = rootfs.get("diff_ids")
    if not isinstance(diff_ids, list) or not diff_ids or not all(isinstance(x, str) for x in diff_ids):
        raise ImageError("image config diff_ids are invalid")
    if len(diff_ids) > limits.max_layers:
        raise ImageError("image has too many layers")
    cfg = config.get("config")
    if not isinstance(cfg, dict):
        raise ImageError("image config is missing runtime configuration")
    user = cfg.get("User")
    if not isinstance(user, str) or not user.strip():
        raise ImageError("image runtime user must be non-root")
    user_name = user.strip().split(":", 1)[0]
    if user_name in ("root", "0"):
        raise ImageError("image runtime user must be non-root")
    env = cfg.get("Env")
    labels = cfg.get("Labels")
    if env is None:
        env = []
    if labels is None:
        labels = {}
    if not isinstance(env, list) or not all(isinstance(x, str) for x in env):
        raise ImageError("image environment configuration is invalid")
    if not isinstance(labels, dict):
        raise ImageError("image label configuration is invalid")
    for item in env:
        key, _, value = item.partition("=")
        if SENSITIVE_RE.search(key) or "-----BEGIN" in value and "PRIVATE KEY" in value:
            raise ImageError("sensitive configuration detected")
    for key, value in labels.items():
        if SENSITIVE_RE.search(str(key)) or "-----BEGIN" in str(value) and "PRIVATE KEY" in str(value):
            raise ImageError("sensitive configuration detected")
    jupyter = None
    for key in ("lab.jupyter", "lab.example/jupyter"):
        if key in labels:
            jupyter = str(labels[key]).lower() == "true"
    if jupyter is None:
        cmd = list(cfg.get("Cmd") or []) + list(cfg.get("Entrypoint") or [])
        if any("jupyter" in str(x).lower() for x in cmd):
            jupyter = True
    return diff_ids, {"jupyter": jupyter}


def _write_tar_member(archive: tarfile.TarFile, name: str, data_or_path, size: int | None = None):
    info = tarfile.TarInfo(name)
    info.mode = 0o644
    info.uid = 0
    info.gid = 0
    info.uname = ""
    info.gname = ""
    info.mtime = 0
    if isinstance(data_or_path, (bytes, bytearray)):
        info.size = len(data_or_path)
        archive.addfile(info, io.BytesIO(data_or_path))
    else:
        info.size = size
        with pathlib.Path(data_or_path).open("rb") as source:
            archive.addfile(info, source)


def _write_oci_archive(output: pathlib.Path, config_path: pathlib.Path, layer_paths: list[pathlib.Path],
                       config_digest: str, layer_digests: list[str], layer_media: list[str],
                       limits: Limits) -> tuple[str, int, int]:
    config_size = config_path.stat().st_size
    manifest = {
        "schemaVersion": 2,
        "mediaType": OCI_MANIFEST,
        "config": {"mediaType": OCI_CONFIG, "digest": config_digest, "size": config_size},
        "layers": [
            {"mediaType": media, "digest": digest, "size": path.stat().st_size}
            for path, digest, media in zip(layer_paths, layer_digests, layer_media)
        ],
    }
    manifest_bytes = json.dumps(manifest, separators=(",", ":"), sort_keys=True).encode()
    manifest_digest = "sha256:" + hashlib.sha256(manifest_bytes).hexdigest()
    index = {
        "schemaVersion": 2,
        "mediaType": OCI_INDEX,
        "manifests": [{
            "mediaType": OCI_MANIFEST,
            "digest": manifest_digest,
            "size": len(manifest_bytes),
            "platform": {"architecture": "amd64", "os": "linux"},
        }],
    }
    index_bytes = json.dumps(index, separators=(",", ":"), sort_keys=True).encode()
    layout = b'{"imageLayoutVersion":"1.0.0"}'
    blobs = {config_digest: config_path}
    for path, digest in zip(layer_paths, layer_digests):
        blobs[digest] = path
    temp = output.with_name(output.name + ".tmp")
    total = 0
    with tarfile.open(temp, "w") as archive:
        _write_tar_member(archive, "oci-layout", layout)
        _write_tar_member(archive, "index.json", index_bytes)
        _write_tar_member(archive, "blobs/sha256/" + manifest_digest.split(":", 1)[1], manifest_bytes)
        for digest in sorted(blobs):
            path = blobs[digest]
            size = path.stat().st_size
            _write_tar_member(archive, "blobs/sha256/" + digest.split(":", 1)[1], path, size)
            total += size
    output.parent.mkdir(parents=True, exist_ok=True)
    temp.replace(output)
    return manifest_digest, output.stat().st_size, config_size


def normalize_components(config_path: pathlib.Path, layer_paths: list[pathlib.Path], work: pathlib.Path,
                         limits: Limits, output: pathlib.Path | None = None) -> NormalizedImage:
    if not layer_paths or len(layer_paths) > limits.max_layers:
        raise ImageError("image must contain a supported number of layers")
    config_bytes = _json_bytes(config_path, limits.max_manifest_bytes)
    config = _json(config_bytes, "image config is not valid JSON")
    diff_ids, extra = _validate_config(config, limits)
    if len(diff_ids) != len(layer_paths):
        raise ImageError("image config diff_ids do not match layers")
    # Canonical config bytes make Docker-save and OCI inputs with the same
    # semantic image produce the same normalized OCI manifest digest.
    canonical_config = work / "config.canonical.json"
    canonical_config.write_bytes(json.dumps(config, separators=(",", ":"), sort_keys=True).encode())
    config_path = canonical_config
    config_digest, config_size = sha256_file(config_path)
    diff_digests: list[str] = []
    layer_media: list[str] = []
    layer_digests: list[str] = []
    rootfs: dict[str, tuple[str, str]] = {}
    total = 0
    for index, path in enumerate(layer_paths):
        media = _detect_layer_media(path)
        uncompressed, diff = _uncompressed_layer(path, work, limits, index)
        try:
            if diff != diff_ids[index]:
                raise ImageError("layer diff id mismatch")
            entries, total = _validate_layer_tar(uncompressed, limits, total)
            _apply_rootfs(rootfs, entries)
        finally:
            # Keep only the original compressed layer for normalized output;
            # deleting the temporary uncompressed layer per iteration bounds
            # temporary disk use instead of holding every layer at once.
            if uncompressed != path:
                try:
                    uncompressed.unlink()
                except FileNotFoundError:
                    pass
        layer_digest, _ = sha256_file(path)
        diff_digests.append(diff)
        layer_media.append(media)
        layer_digests.append(layer_digest)
    # Validate all symlink/hardlink edges for escape/cycle, and resolve the
    # required /bin/sh through image-internal links (merged-/usr, dash, etc.).
    for link_path, (kind, _target) in rootfs.items():
        if kind in ("symlink", "hardlink"):
            _resolve_virtual(rootfs, link_path, require_file=False)
    resolved_shell = _resolve_virtual(rootfs, "bin/sh", require_file=True)
    if resolved_shell is None:
        raise ImageError("required file /bin/sh is missing")
    output = output or (work / "normalized.oci.tar")
    manifest_digest, archive_size, _ = _write_oci_archive(
        output, config_path, layer_paths, config_digest, layer_digests, layer_media, limits)
    checks = [
        {"name": "architecture", "ok": True, "message": "linux/amd64"},
        {"name": "manifest", "ok": True, "message": "single image manifest"},
        {"name": "config", "ok": True, "message": "config and rootfs are valid"},
        {"name": "diff_ids", "ok": True, "message": "layer diff IDs match config"},
        {"name": "layers", "ok": True, "message": "layers are valid tar archives"},
        {"name": "paths", "ok": True, "message": "no unsafe archive or layer paths"},
        {"name": "sensitive_config", "ok": True, "message": "no known sensitive configuration detected"},
        {"name": "runtime", "ok": True, "message": "non-root runtime user"},
        {"name": "required_files", "ok": True, "message": "/bin/sh is present"},
    ]
    return NormalizedImage(archive_path=output, digest=manifest_digest, checks=checks,
                           jupyter=extra["jupyter"], size_bytes=archive_size)


def validate_and_normalize_archive(archive_path: pathlib.Path, work: pathlib.Path, limits: Limits,
                                   output: pathlib.Path | None = None) -> NormalizedImage:
    work.mkdir(parents=True, exist_ok=True)
    files = _extract_outer(archive_path, work, limits)
    names = set(files)
    oci = "oci-layout" in names or "index.json" in names
    docker = "manifest.json" in names
    if oci and docker:
        raise ImageError("archive is ambiguous: both Docker save and OCI markers are present")
    if oci:
        if "oci-layout" not in names or "index.json" not in names:
            raise ImageError("OCI archive is missing oci-layout or index.json")
        layout = _json(_json_bytes(files["oci-layout"], limits.max_manifest_bytes), "OCI layout is invalid")
        if layout.get("imageLayoutVersion") != "1.0.0":
            raise ImageError("OCI layout version is not supported")
        index = _json(_json_bytes(files["index.json"], limits.max_manifest_bytes), "OCI index is invalid")
        manifests = index.get("manifests") if isinstance(index, dict) else None
        if not isinstance(manifests, list) or len(manifests) != 1:
            raise ImageError("OCI archive must contain exactly one image")
        descriptor = manifests[0]
        _check_descriptor(descriptor)
        if descriptor.get("mediaType") != OCI_MANIFEST:
            raise ImageError("OCI archive does not point to an OCI manifest")
        platform = descriptor.get("platform")
        if platform is not None and (platform.get("os") != "linux" or platform.get("architecture") != "amd64"):
            raise ImageError("image must be linux/amd64")
        manifest_path = _require_blob(files, descriptor, limits, "manifest")
        manifest = _json(_json_bytes(manifest_path, limits.max_manifest_bytes), "OCI manifest is invalid")
        if manifest.get("mediaType") != OCI_MANIFEST:
            raise ImageError("OCI manifest media type is not supported")
        config_path = _require_blob(files, manifest.get("config"), limits, "config")
        layers = manifest.get("layers")
        if not isinstance(layers, list) or not layers:
            raise ImageError("image manifest has no layers")
        layer_paths = []
        for descriptor in layers:
            _check_descriptor(descriptor)
            if descriptor.get("mediaType") not in (OCI_LAYER_TAR, OCI_LAYER_GZIP):
                raise ImageError("image layer media type is not supported")
            layer_paths.append(_require_blob(files, descriptor, limits, "layer"))
        return normalize_components(config_path, layer_paths, work, limits, output)
    if not docker:
        raise ImageError("archive is neither Docker save nor OCI")
    manifest = _json(_json_bytes(files["manifest.json"], limits.max_manifest_bytes), "Docker manifest is invalid")
    if not isinstance(manifest, list) or len(manifest) != 1 or not isinstance(manifest[0], dict):
        raise ImageError("Docker save must contain exactly one image")
    entry = manifest[0]
    config_name = entry.get("Config")
    layer_names = entry.get("Layers")
    if not isinstance(config_name, str) or not isinstance(layer_names, list) or not layer_names or \
            not all(isinstance(x, str) for x in layer_names):
        raise ImageError("Docker save manifest is invalid")
    config_path = files.get(_tar_path(config_name, outer=True))
    if config_path is None:
        raise ImageError("Docker save config is missing")
    layer_paths = []
    for name in layer_names:
        path = files.get(_tar_path(name, outer=True))
        if path is None:
            raise ImageError("Docker save layer is missing")
        layer_paths.append(path)
    return normalize_components(config_path, layer_paths, work, limits, output)


def make_oci_archive(output: pathlib.Path, config: dict, layers: list[tuple[str, bytes]], *,
                     compress_layers: bool = False) -> tuple[str, bytes]:
    """Tiny fixture builder used by tests/samples; layers are (media_or_tar bytes)."""
    work = pathlib.Path(tempfile.mkdtemp(prefix="r57-build-"))
    try:
        config_path = work / "config.json"
        config_path.write_text(json.dumps(config, separators=(",", ":"), sort_keys=True))
        config_digest, config_size = sha256_file(config_path)
        layer_paths = []
        layer_digests = []
        layer_media = []
        for index, (_, tar_bytes) in enumerate(layers):
            path = work / f"layer-{index}.tar"
            if compress_layers:
                with gzip.open(path, "wb") as out:
                    out.write(tar_bytes)
            else:
                path.write_bytes(tar_bytes)
            digest, _ = sha256_file(path)
            layer_paths.append(path)
            layer_digests.append(digest)
            layer_media.append(OCI_LAYER_GZIP if compress_layers else OCI_LAYER_TAR)
        manifest = {
            "schemaVersion": 2, "mediaType": OCI_MANIFEST,
            "config": {"mediaType": OCI_CONFIG, "digest": config_digest, "size": config_size},
            "layers": [{"mediaType": media, "digest": digest, "size": path.stat().st_size}
                       for path, digest, media in zip(layer_paths, layer_digests, layer_media)],
        }
        manifest_bytes = json.dumps(manifest, separators=(",", ":"), sort_keys=True).encode()
        manifest_digest = "sha256:" + hashlib.sha256(manifest_bytes).hexdigest()
        index = {"schemaVersion": 2, "mediaType": OCI_INDEX, "manifests": [{
            "mediaType": OCI_MANIFEST, "digest": manifest_digest, "size": len(manifest_bytes),
            "platform": {"architecture": "amd64", "os": "linux"},
        }]}
        index_bytes = json.dumps(index, separators=(",", ":"), sort_keys=True).encode()
        output.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(output, "w") as archive:
            _write_tar_member(archive, "oci-layout", b'{"imageLayoutVersion":"1.0.0"}')
            _write_tar_member(archive, "index.json", index_bytes)
            _write_tar_member(archive, "blobs/sha256/" + manifest_digest.split(":", 1)[1], manifest_bytes)
            _write_tar_member(archive, "blobs/sha256/" + config_digest.split(":", 1)[1], config_path, config_size)
            for path, digest in zip(layer_paths, layer_digests):
                _write_tar_member(archive, "blobs/sha256/" + digest.split(":", 1)[1], path, path.stat().st_size)
        return manifest_digest, output.read_bytes()
    finally:
        shutil.rmtree(work)

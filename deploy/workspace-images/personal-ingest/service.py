#!/usr/bin/env python3
"""Internal personal-image artifact service (W3/R57).

The service owns per-object private upload state and normalized OCI content.
It authenticates W2 and W1 separately, streams chunks to disk, pins registry
tag resolution, validates images without executing or unpacking them to the
host, and serves verified read-only OCI archives only to the read credential.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import errno
import hashlib
import hmac
import http.server
import ipaddress
import json
import os
import pathlib
import re
import shutil
import socket
import ssl
import sys
import threading
import time
import urllib.parse
import uuid
from dataclasses import dataclass

from imagecheck import ImageError, Limits, NormalizedImage, validate_and_normalize_archive
from registry import RegistryError, RegistryResolver

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
CHUNK_BYTES = 8 * 1024 * 1024
MAX_JSON_BYTES = 1024 * 1024
ALLOWED_POOLS = {"cpu", "gpu-standard"}
ALLOWED_SOURCES = {"upload", "registry"}


def utcnow() -> float:
    return time.time()


def rfc3339(epoch: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


@dataclass
class Settings:
    root: pathlib.Path
    write_token: str
    read_token: str
    limits: Limits
    max_object_bytes: int
    max_owner_bytes: int
    max_total_bytes: int
    upload_ttl: float
    failed_ttl: float
    rate_limit: float
    rate_burst: int
    registry_allowlist: list[str]
    registry_ca_file: str | None
    allow_loopback_registry: bool
    registry_timeout: float
    chunk_bytes: int = CHUNK_BYTES
    workers: int = 2

    def validate(self) -> None:
        if not self.write_token or not self.read_token or hmac.compare_digest(self.write_token, self.read_token):
            raise ValueError("separate non-empty write and read tokens are required")
        for value in (self.max_object_bytes, self.max_owner_bytes, self.max_total_bytes, self.chunk_bytes, self.workers):
            if value <= 0:
                raise ValueError("size and worker limits must be positive")
        if self.chunk_bytes != CHUNK_BYTES:
            raise ValueError("chunk size is fixed at 8 MiB")
        if self.upload_ttl < 0 or self.failed_ttl < 0 or self.rate_limit < 0 or self.rate_burst <= 0:
            raise ValueError("invalid expiry or rate limits")


class RateLimiter:
    def __init__(self, rate: float, burst: int):
        self.rate = rate
        self.burst = burst
        self.tokens = float(burst)
        self.updated = time.monotonic()
        self.lock = threading.Lock()

    def acquire(self) -> bool:
        if self.rate == 0:
            return True
        with self.lock:
            now = time.monotonic()
            self.tokens = min(float(self.burst), self.tokens + (now - self.updated) * self.rate)
            self.updated = now
            if self.tokens < 1:
                return False
            self.tokens -= 1
            return True


class Store:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.root = settings.root
        self.objects_dir = self.root / "objects"
        self.uploads_dir = self.root / "uploads"
        self.work_dir = self.root / "work"
        self.blobs_dir = self.root / "blobs"
        for directory in (self.objects_dir, self.uploads_dir, self.work_dir, self.blobs_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.locks_guard = threading.Lock()
        self.locks: dict[str, threading.RLock] = {}
        self.quota_lock = threading.RLock()

    def lock(self, object_id: str) -> threading.RLock:
        with self.locks_guard:
            return self.locks.setdefault(object_id, threading.RLock())

    def _meta_path(self, object_id: str) -> pathlib.Path:
        return self.objects_dir / (object_id + ".json")

    def _upload_path(self, object_id: str) -> pathlib.Path:
        return self.uploads_dir / (object_id + ".bin")

    def _work_path(self, object_id: str) -> pathlib.Path:
        return self.work_dir / object_id

    def load(self, object_id: str) -> dict | None:
        path = self._meta_path(object_id)
        try:
            return json.loads(path.read_text())
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            return None

    def save(self, meta: dict) -> None:
        path = self._meta_path(meta["id"])
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(meta, sort_keys=True, separators=(",", ":")))
        os.replace(temp, path)

    def all_objects(self) -> list[dict]:
        result = []
        for path in sorted(self.objects_dir.glob("*.json")):
            try:
                meta = json.loads(path.read_text())
            except (OSError, ValueError):
                continue
            if isinstance(meta, dict) and isinstance(meta.get("id"), str):
                result.append(meta)
        return result

    def object_bytes(self, meta: dict) -> int:
        if meta.get("status") in ("failed", "revoked"):
            return 0
        if meta.get("source") == "upload":
            return int(meta.get("size_bytes") or 0)
        try:
            return self._blob_path(meta["digest"]).stat().st_size if meta.get("digest") else 0
        except (KeyError, OSError):
            return 0

    def owner_usage(self, owner_id: str, exclude_id: str | None = None) -> int:
        with self.quota_lock:
            return sum(self.object_bytes(meta) for meta in self.all_objects()
                       if meta.get("owner_id") == owner_id and meta.get("id") != exclude_id)

    def total_usage(self, exclude_id: str | None = None) -> int:
        with self.quota_lock:
            return sum(self.object_bytes(meta) for meta in self.all_objects() if meta.get("id") != exclude_id)

    def _blob_path(self, digest: str) -> pathlib.Path:
        if not isinstance(digest, str) or not DIGEST_RE.fullmatch(digest):
            raise ValueError("invalid digest")
        return self.blobs_dir / (digest.split(":", 1)[1] + ".oci")

    def blob_path(self, digest: str) -> pathlib.Path | None:
        try:
            path = self._blob_path(digest)
        except ValueError:
            return None
        return path if path.is_file() else None

    def has_verified_digest(self, digest: str) -> bool:
        return any(meta.get("status") == "verified" and meta.get("digest") == digest for meta in self.all_objects())

    def store_blob(self, source: pathlib.Path, digest: str) -> None:
        target = self._blob_path(digest)
        if target.exists():
            source.unlink()
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(source, target)
        except OSError:
            shutil.copyfile(source, target)
            source.unlink()

    def release_blob_if_unused(self, digest: str | None) -> None:
        if not digest:
            return
        if not self.has_verified_digest(digest):
            try:
                self._blob_path(digest).unlink()
            except (FileNotFoundError, ValueError):
                pass

    def remove_object(self, object_id: str) -> None:
        meta = self.load(object_id)
        try:
            self._meta_path(object_id).unlink()
        except FileNotFoundError:
            pass
        for path in (self._upload_path(object_id),):
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        shutil.rmtree(self._work_path(object_id), ignore_errors=True)
        if meta:
            self.release_blob_if_unused(meta.get("digest"))

    def cleanup_expired(self, now: float | None = None) -> int:
        now = utcnow() if now is None else now
        removed = 0
        for meta in self.all_objects():
            status = meta.get("status")
            updated = float(meta.get("updated_at", meta.get("created_at", 0)))
            if status in ("uploading", "checking") and now - updated > self.settings.upload_ttl:
                with self.lock(meta["id"]):
                    self.remove_object(meta["id"])
                    removed += 1
            elif status == "failed" and now - updated > self.settings.failed_ttl:
                with self.lock(meta["id"]):
                    self.remove_object(meta["id"])
                    removed += 1
        return removed


class Authenticator:
    def __init__(self, write_token: str, read_token: str):
        self.write_token = write_token
        self.read_token = read_token

    def role(self, header: str | None) -> str | None:
        if not header or not header.startswith("Bearer "):
            return None
        supplied = header[len("Bearer "):].strip()
        if not supplied:
            return None
        if hmac.compare_digest(supplied, self.write_token):
            return "write"
        if hmac.compare_digest(supplied, self.read_token):
            return "read"
        return None


class Job:
    def __init__(self):
        self.cancel = threading.Event()


class ArtifactService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.store = Store(settings)
        self.auth = Authenticator(settings.write_token, settings.read_token)
        self.write_limiter = RateLimiter(settings.rate_limit, settings.rate_burst)
        self.read_limiter = RateLimiter(settings.rate_limit, settings.rate_burst)
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=settings.workers)
        self.jobs: dict[str, tuple[Job, concurrent.futures.Future]] = {}
        self.jobs_lock = threading.Lock()
        # A checking object is durable work. Recover it after a restart; the
        # pinned registry digest (if already resolved) is used again.
        for meta in self.store.all_objects():
            if meta.get("status") == "checking":
                self._schedule(meta["id"])

    def public(self, meta: dict) -> dict:
        result = {
            "id": meta["id"],
            "status": meta["status"],
            "offset": int(meta.get("offset", 0)),
            "size_bytes": int(meta.get("size_bytes", 0)),
        }
        if meta.get("status") == "uploading" and result["offset"] > 0 and meta.get("chunk_hashes"):
            result["chunk_hashes"] = list(meta["chunk_hashes"])
        if meta.get("digest"):
            result["digest"] = meta["digest"]
        if meta.get("checks") is not None:
            result["checks"] = meta["checks"]
        if meta.get("reason"):
            result["reason"] = meta["reason"]
        if meta.get("jupyter") is not None:
            result["jupyter"] = bool(meta["jupyter"])
        return result

    def _quota_ok(self, owner_id: str, size: int, exclude_id: str | None = None) -> bool:
        if size > self.settings.max_object_bytes:
            return False
        if self.store.owner_usage(owner_id, exclude_id) + size > self.settings.max_owner_bytes:
            return False
        if self.store.total_usage(exclude_id) + size > self.settings.max_total_bytes:
            return False
        return True

    def create_or_get(self, object_id: str, body: dict) -> tuple[int, dict]:
        owner = body.get("owner_id")
        pool = body.get("pool")
        source = body.get("source")
        if not isinstance(owner, str) or not UUID_RE.fullmatch(owner):
            raise RequestError(400, "owner_id must be a UUID")
        if not isinstance(pool, str) or pool not in ALLOWED_POOLS:
            raise RequestError(400, "pool is not supported")
        if not isinstance(source, str) or source not in ALLOWED_SOURCES:
            raise RequestError(400, "source is not supported")
        reference = body.get("reference")
        size = body.get("size_bytes")
        if source == "upload":
            if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
                raise RequestError(400, "upload source requires a positive size_bytes")
            reference = None
        else:
            if not isinstance(reference, str) or not reference or len(reference) > 512:
                raise RequestError(400, "registry source requires an allowed reference")
            if size is not None and (not isinstance(size, int) or isinstance(size, bool) or size < 0):
                raise RequestError(400, "size_bytes is invalid")
            size = int(size or 0)
        with self.store.lock(object_id):
            meta = self.store.load(object_id)
            if meta is not None:
                if (meta.get("owner_id") != owner or meta.get("pool") != pool or meta.get("source") != source or
                        meta.get("reference") != reference or
                        (source == "upload" and meta.get("size_bytes") != size)):
                    raise RequestError(409, "object id already belongs to a different immutable request")
                return 200, self.public(meta)
            # Quota is charged only for a new object. Replaying an existing
            # object's PUT must not count its own reserved size a second time
            # (which made an idempotent replay near the owner/total limit 507).
            if source == "upload" and not self._quota_ok(owner, size):
                raise RequestError(507, "storage quota exceeded")
            now = utcnow()
            meta = {
                "id": object_id, "owner_id": owner, "pool": pool, "source": source,
                "reference": reference, "status": "uploading" if source == "upload" else "checking",
                "offset": 0, "size_bytes": size, "chunks": [], "chunk_hashes": [],
                "created_at": now, "updated_at": now,
                "upload_sha256": None, "digest": None, "checks": None, "reason": None,
                "jupyter": None, "pinned_registry_digest": None,
            }
            if source == "upload":
                self.store._upload_path(object_id).write_bytes(b"")
            else:
                meta["size_bytes"] = size
            self.store.save(meta)
            result = self.public(meta)
        if source == "registry":
            self._schedule(object_id)
        return 201, result

    def get(self, object_id: str) -> tuple[int, dict]:
        meta = self.store.load(object_id)
        if meta is None:
            raise RequestError(404, "artifact not found")
        return 200, self.public(meta)

    def _read_chunk_body(self, handler, chunk_bytes: int) -> bytes:
        length_header = handler.headers.get("Content-Length")
        if length_header is None:
            raise RequestError(411, "Content-Length is required")
        try:
            length = int(length_header)
        except ValueError:
            raise RequestError(400, "Content-Length is invalid")
        if length <= 0 or length > chunk_bytes:
            raise RequestError(413, "chunk exceeds the configured 8 MiB limit")
        data = handler.rfile.read(length)
        if len(data) != length:
            raise RequestError(400, "chunk body is incomplete")
        return data

    def put_chunk(self, object_id: str, offset: int, header_hash: str | None, data: bytes) -> tuple[int, dict]:
        if not isinstance(header_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", header_hash):
            raise RequestError(400, "X-Chunk-SHA256 must be lowercase sha256 hex")
        actual = hashlib.sha256(data).hexdigest()
        if not hmac.compare_digest(actual, header_hash):
            raise RequestError(400, "chunk sha256 mismatch")
        with self.store.lock(object_id):
            meta = self.store.load(object_id)
            if meta is None:
                raise RequestError(404, "artifact not found")
            if meta.get("source") != "upload":
                raise RequestError(409, "registry artifacts do not accept chunks")
            if meta.get("status") != "uploading":
                raise RequestError(409, "artifact is not accepting chunks")
            size = int(meta.get("size_bytes", 0))
            current = int(meta.get("offset", 0))
            if offset > current:
                raise RequestError(409, "offset conflict", {"offset": current})
            if offset < current:
                match = next((chunk for chunk in meta.get("chunks", []) if chunk.get("offset") == offset), None)
                if not match or match.get("length") != len(data) or match.get("sha256") != header_hash:
                    raise RequestError(409, "offset conflict", {"offset": current})
                stored = self._range_sha(self.store._upload_path(object_id), offset, len(data))
                if stored != header_hash:
                    raise RequestError(409, "stored chunk differs", {"offset": current})
                return 200, {"offset": current}
            if len(data) > self.settings.chunk_bytes or offset + len(data) > size:
                raise RequestError(413, "chunk exceeds the accepted size")
            if len(data) < self.settings.chunk_bytes and offset + len(data) != size:
                raise RequestError(400, "non-final chunk must be 8 MiB")
            path = self.store._upload_path(object_id)
            try:
                if not path.exists():
                    raise RequestError(404, "upload storage is missing")
                with path.open("r+b") as target:
                    target.truncate(current)
                    target.seek(offset)
                    target.write(data)
                    target.flush()
                    os.fsync(target.fileno())
            except OSError as exc:
                if exc.errno == errno.ENOSPC:
                    raise RequestError(507, "upload storage is full")
                raise RequestError(500, "upload storage failure")
            meta["offset"] = current + len(data)
            meta.setdefault("chunks", []).append({"offset": offset, "length": len(data), "sha256": header_hash})
            meta.setdefault("chunk_hashes", []).append(header_hash)
            meta["updated_at"] = utcnow()
            self.store.save(meta)
            return 200, {"offset": meta["offset"]}

    def _range_sha(self, path: pathlib.Path, offset: int, length: int) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            source.seek(offset)
            remaining = length
            while remaining > 0:
                chunk = source.read(min(1024 * 1024, remaining))
                if not chunk:
                    return ""
                digest.update(chunk)
                remaining -= len(chunk)
        return digest.hexdigest()

    def _schedule(self, object_id: str) -> None:
        with self.jobs_lock:
            if object_id in self.jobs:
                return
            job = Job()
            self.jobs[object_id] = job
        try:
            future = self.executor.submit(self._run_job, object_id, job)
        except Exception:
            with self.jobs_lock:
                self.jobs.pop(object_id, None)
            return
        future.add_done_callback(lambda _future, key=object_id, this_job=job: self._drop_job(key, this_job))

    def _drop_job(self, object_id: str, job: Job) -> None:
        with self.jobs_lock:
            if self.jobs.get(object_id) is job:
                self.jobs.pop(object_id, None)

    def _run_job(self, object_id: str, job: Job) -> None:
        meta = None
        try:
            if job.cancel.is_set():
                return
            meta = self.store.load(object_id)
            if not meta or meta.get("status") != "checking":
                return
            if meta.get("source") == "upload":
                self._validate_upload(meta, job)
            else:
                self._resolve_registry(meta, job)
        except Exception:
            try:
                self._save_failed(meta or {"id": object_id}, "image check failed")
            except Exception:
                pass
        finally:
            work = self.store._work_path(object_id)
            shutil.rmtree(work, ignore_errors=True)
            with self.store.lock(object_id):
                current = self.store.load(object_id)
                if current and current.get("status") == "revoked":
                    try:
                        self.store._upload_path(object_id).unlink()
                    except FileNotFoundError:
                        pass

    def _save_failed(self, meta: dict, reason: str) -> dict:
        object_id = meta.get("id")
        if not isinstance(object_id, str):
            return meta
        with self.store.lock(object_id):
            current = self.store.load(object_id)
            if not current or current.get("status") != "checking":
                return current or meta
            if meta.get("upload_sha256"):
                current["upload_sha256"] = meta["upload_sha256"]
            if meta.get("pinned_registry_digest"):
                current["pinned_registry_digest"] = meta["pinned_registry_digest"]
            current["status"] = "failed"
            current["reason"] = reason
            current["checks"] = [{"name": "image", "ok": False, "message": reason}]
            current["updated_at"] = utcnow()
            self.store.save(current)
            return current

    def _finish_image(self, meta: dict, image: NormalizedImage) -> dict:
        object_id = meta["id"]
        with self.store.lock(object_id):
            current = self.store.load(object_id)
            if not current or current.get("status") != "checking":
                # A late worker must never overwrite revoke/failed/verified.
                return current or meta
            if meta.get("upload_sha256"):
                current["upload_sha256"] = meta["upload_sha256"]
            if meta.get("pinned_registry_digest"):
                current["pinned_registry_digest"] = meta["pinned_registry_digest"]
            if meta.get("manifest_digest"):
                current["manifest_digest"] = meta["manifest_digest"]
            archive = image.archive_path
            digest = image.digest
            archive_size = archive.stat().st_size
            owner = current["owner_id"]
            if self.store.owner_usage(owner, object_id) + archive_size > self.settings.max_owner_bytes or \
                    self.store.total_usage(object_id) + archive_size > self.settings.max_total_bytes or \
                    archive_size > self.settings.max_object_bytes:
                current["status"] = "failed"
                current["reason"] = "storage quota exceeded"
                current["checks"] = [{"name": "image", "ok": False, "message": "storage quota exceeded"}]
                current["updated_at"] = utcnow()
                self.store.save(current)
                return current
            try:
                self.store.store_blob(archive, digest)
            except OSError as exc:
                reason = "upload storage is full" if exc.errno == errno.ENOSPC else "content storage failure"
                current["status"] = "failed"
                current["reason"] = reason
                current["checks"] = [{"name": "image", "ok": False, "message": reason}]
                current["updated_at"] = utcnow()
                self.store.save(current)
                return current
            current["digest"] = digest
            current["status"] = "verified"
            current["checks"] = image.checks
            current["reason"] = None
            current["jupyter"] = image.jupyter
            current["size_bytes"] = archive_size if current.get("source") == "registry" else current.get("size_bytes")
            current["updated_at"] = utcnow()
            self.store.save(current)
            try:
                self.store._upload_path(object_id).unlink()
            except FileNotFoundError:
                pass
            return current

    def _validate_upload(self, meta: dict, job: Job | None = None) -> dict:
        if job and job.cancel.is_set():
            return meta
        path = self.store._upload_path(meta["id"])
        if not path.is_file():
            return self._save_failed(meta, "uploaded content is missing")
        expected = int(meta.get("size_bytes", 0))
        if path.stat().st_size != expected:
            return self._save_failed(meta, "uploaded content length mismatch")
        file_hash = hashlib.sha256()
        with path.open("rb") as source:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                file_hash.update(chunk)
        meta["upload_sha256"] = file_hash.hexdigest()
        work = self.store._work_path(meta["id"])
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True, exist_ok=True)
        try:
            image = validate_and_normalize_archive(path, work, self.settings.limits,
                                                   output=work / "normalized.oci.tar")
            return self._finish_image(meta, image)
        except ImageError as exc:
            return self._save_failed(meta, exc.message)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _resolve_registry(self, meta: dict, job: Job | None = None) -> dict:
        object_id = meta["id"]
        work = self.store._work_path(object_id)
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True, exist_ok=True)
        resolver = RegistryResolver(
            self.settings.registry_allowlist, ca_file=self.settings.registry_ca_file,
            allow_loopback=self.settings.allow_loopback_registry,
            timeout=self.settings.registry_timeout)

        def pin_current(pin: str) -> None:
            with self.store.lock(object_id):
                current = self.store.load(object_id)
                if not current or current.get("status") != "checking":
                    raise RegistryError("cancelled")
                stored = current.get("pinned_registry_digest")
                if stored is None:
                    current["pinned_registry_digest"] = pin
                    current["updated_at"] = utcnow()
                    self.store.save(current)
                elif stored != pin:
                    raise RegistryError("registry pin changed")

        is_cancelled = (lambda: job.cancel.is_set()) if job else (lambda: False)
        try:
            resolution = resolver.resolve(meta["reference"], meta.get("pinned_registry_digest"), work,
                                          self.settings.limits, output=work / "normalized.oci.tar",
                                          on_pin=pin_current, is_cancelled=is_cancelled)
            meta["pinned_registry_digest"] = resolution.pinned_digest
            meta["manifest_digest"] = resolution.manifest_digest
            return self._finish_image(meta, resolution.image)
        except RegistryError as exc:
            if exc.pinned_digest:
                meta["pinned_registry_digest"] = exc.pinned_digest
            return self._save_failed(meta, exc.message)
        except Exception:
            return self._save_failed(meta, "registry image validation failed")
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def complete(self, object_id: str) -> tuple[int, dict]:
        with self.store.lock(object_id):
            meta = self.store.load(object_id)
            if meta is None:
                raise RequestError(404, "artifact not found")
            if meta.get("status") in ("verified", "failed", "revoked", "checking"):
                return 200, self.public(meta)
            if meta.get("source") == "upload":
                if meta.get("offset", 0) != meta.get("size_bytes", 0):
                    raise RequestError(409, "upload is not complete", {"offset": meta.get("offset", 0)})
            meta["status"] = "checking"
            meta["reason"] = None
            meta["updated_at"] = utcnow()
            self.store.save(meta)
            result = self.public(meta)
        self._schedule(object_id)
        return 200, result

    def retry(self, object_id: str) -> tuple[int, dict]:
        with self.store.lock(object_id):
            meta = self.store.load(object_id)
            if meta is None:
                raise RequestError(404, "artifact not found")
            if meta.get("status") == "revoked":
                raise RequestError(409, "revoked artifact cannot be retried")
            if meta.get("status") != "failed":
                raise RequestError(409, "only a failed artifact can be retried")
            meta["status"] = "checking"
            meta["reason"] = None
            meta["checks"] = None
            meta["updated_at"] = utcnow()
            self.store.save(meta)
            result = self.public(meta)
        self._schedule(object_id)
        return 200, result

    def revoke(self, object_id: str) -> tuple[int, dict]:
        with self.store.lock(object_id):
            meta = self.store.load(object_id)
            if meta is None:
                raise RequestError(404, "artifact not found")
            if meta.get("status") == "revoked":
                return 200, self.public(meta)
            meta["status"] = "revoked"
            meta["reason"] = "revoked"
            meta["updated_at"] = utcnow()
            self.store.save(meta)
            with self.jobs_lock:
                job = self.jobs.get(object_id)
                if job:
                    job.cancel.set()
            if job is None:
                shutil.rmtree(self.store._work_path(object_id), ignore_errors=True)
                try:
                    self.store._upload_path(object_id).unlink()
                except FileNotFoundError:
                    pass
            self.store.release_blob_if_unused(meta.get("digest"))
            result = self.public(meta)
        return 200, result

    def open_content(self, object_id: str, digest: str):
        if not isinstance(digest, str) or not DIGEST_RE.fullmatch(digest):
            raise RequestError(400, "digest is invalid")
        # Hold the object lock until the file is opened. A concurrent revoke or
        # cleanup can then unlink the shared blob without breaking an already
        # authorized, open read descriptor.
        with self.store.lock(object_id):
            meta = self.store.load(object_id)
            if meta is None or meta.get("status") != "verified" or meta.get("digest") != digest:
                raise RequestError(404, "verified content is not available")
            path = self.store.blob_path(digest)
            if path is None:
                raise RequestError(404, "verified content is not available")
            try:
                handle = path.open("rb")
                size = os.fstat(handle.fileno()).st_size
            except OSError:
                raise RequestError(404, "verified content is not available")
            return handle, size


class RequestError(Exception):
    def __init__(self, status: int, message: str, extra: dict | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra or {}


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "lab-personal-ingest/1"

    def log_message(self, fmt, *args):
        # Do not log credentials or query values.
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _json(self, status: int, value: dict) -> None:
        body = json.dumps(value, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str, extra: dict | None = None) -> None:
        value = {"error": message}
        value.update(extra or {})
        self._json(status, value)

    def _body_json(self) -> dict:
        length = self.headers.get("Content-Length")
        if length is None:
            raise RequestError(411, "Content-Length is required")
        try:
            size = int(length)
        except ValueError:
            raise RequestError(400, "Content-Length is invalid")
        if size < 0 or size > MAX_JSON_BYTES:
            raise RequestError(413, "request body is too large")
        data = self.rfile.read(size) if size else b"{}"
        try:
            value = json.loads(data)
        except (ValueError, UnicodeDecodeError):
            raise RequestError(400, "request body must be JSON")
        if not isinstance(value, dict):
            raise RequestError(400, "request body must be a JSON object")
        return value

    @staticmethod
    def _is_content_path(path: str) -> bool:
        # Only object-scoped content is allowed. Digest-only paths are not
        # registered and must not bypass object ownership/revocation checks.
        return bool(re.fullmatch(r"/v1/artifacts/[0-9a-f-]{36}/content", path))

    def _auth_and_limit(self, service: ArtifactService, path: str) -> str:
        role = service.auth.role(self.headers.get("Authorization"))
        if role is None:
            raise RequestError(401, "authentication required")
        if self._is_content_path(path):
            if role != "read":
                raise RequestError(403, "read credential required")
            if not service.read_limiter.acquire():
                raise RequestError(429, "rate limit exceeded")
        else:
            if role != "write":
                raise RequestError(403, "write credential required")
            if not service.write_limiter.acquire():
                raise RequestError(429, "rate limit exceeded")
        return role

    def _dispatch(self) -> None:
        service: ArtifactService = self.server.service
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        try:
            if path in ("/healthz", "/readyz"):
                self._json(200, {"ok": True})
                return
            service.store.cleanup_expired()
            role = self._auth_and_limit(service, path)
            if self._is_content_path(path) and self.command in ("GET", "HEAD"):
                self._content(service, parsed, path)
                return
            match = re.fullmatch(r"/v1/artifacts/([0-9a-f-]{36})(?:/(chunks|complete|retry|revoke))?", path)
            if not match or not UUID_RE.fullmatch(match.group(1)):
                raise RequestError(404, "not found")
            object_id, action = match.group(1), match.group(2)
            if action is None:
                if self.command == "GET":
                    _, item = service.get(object_id)
                    self._json(200, item)
                    return
                if self.command == "PUT":
                    status, item = service.create_or_get(object_id, self._body_json())
                    self._json(status, item)
                    return
                raise RequestError(405, "method not allowed")
            if action == "chunks":
                if self.command != "PUT":
                    raise RequestError(405, "method not allowed")
                offset = self._offset(parsed.query)
                data = service._read_chunk_body(self, service.settings.chunk_bytes)
                _, item = service.put_chunk(object_id, offset, self.headers.get("X-Chunk-SHA256"), data)
                self._json(200, item)
                return
            if action in ("complete", "retry", "revoke"):
                if self.command != "POST":
                    raise RequestError(405, "method not allowed")
                self._body_json()  # enforce the contracts' JSON-object request body
                if action == "complete":
                    _, item = service.complete(object_id)
                elif action == "retry":
                    _, item = service.retry(object_id)
                else:
                    _, item = service.revoke(object_id)
                self._json(200, item)
                return
            raise RequestError(404, "not found")
        except RequestError as exc:
            self._error(exc.status, exc.message, exc.extra)
        except Exception:
            self._error(500, "internal service failure")

    def _offset(self, query: str) -> int:
        values = urllib.parse.parse_qs(query, keep_blank_values=True).get("offset", [])
        if len(values) != 1 or not re.fullmatch(r"[0-9]+", values[0]):
            raise RequestError(400, "offset query parameter is invalid")
        return int(values[0])

    def _content(self, service: ArtifactService, parsed, request_path: str) -> None:
        values = urllib.parse.parse_qs(parsed.query).get("digest", [])
        if len(values) != 1:
            raise RequestError(400, "digest query parameter is required")
        match = re.fullmatch(r"/v1/artifacts/([0-9a-f-]{36})/content", request_path)
        if not match:
            raise RequestError(404, "not found")
        handle, size = service.open_content(match.group(1), values[0])
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.oci.image.layout.v1+tar")
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                with handle:
                    shutil.copyfileobj(handle, self.wfile)
        finally:
            handle.close()

    def do_GET(self):
        self._dispatch()

    def do_HEAD(self):
        self._dispatch()

    def do_PUT(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch()


class IngestServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, service: ArtifactService):
        super().__init__(address, Handler)
        self.service = service


def read_token(path: str) -> str:
    try:
        value = pathlib.Path(path).read_text().strip()
    except OSError:
        raise ValueError("token file is unreadable")
    if not value or any(char.isspace() for char in value):
        raise ValueError("token file must contain one non-empty token")
    return value


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--listen", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=9443)
    ap.add_argument("--storage-dir", required=True)
    ap.add_argument("--write-token-file", required=True)
    ap.add_argument("--read-token-file", required=True)
    ap.add_argument("--tls-cert", default="")
    ap.add_argument("--tls-key", default="")
    ap.add_argument("--max-object-bytes", type=int, default=2 * 1024 ** 3)
    ap.add_argument("--max-owner-bytes", type=int, default=5 * 1024 ** 3)
    ap.add_argument("--max-total-bytes", type=int, default=20 * 1024 ** 3)
    ap.add_argument("--upload-ttl", type=float, default=24 * 3600)
    ap.add_argument("--failed-ttl", type=float, default=24 * 3600)
    ap.add_argument("--rate-limit", type=float, default=0)
    ap.add_argument("--rate-burst", type=int, default=1)
    ap.add_argument("--registry-allowlist", default=os.environ.get("PERSONAL_INGEST_REGISTRY_ALLOWLIST", ""))
    ap.add_argument("--registry-ca-file", default=os.environ.get("PERSONAL_INGEST_REGISTRY_CA_FILE", ""))
    ap.add_argument("--allow-loopback-registry", action="store_true")
    ap.add_argument("--registry-timeout", type=float, default=10)
    ap.add_argument("--max-unpacked-bytes", type=int, default=4 * 1024 ** 3)
    ap.add_argument("--max-layer-bytes", type=int, default=2 * 1024 ** 3)
    ap.add_argument("--max-files", type=int, default=100000)
    ap.add_argument("--max-layers", type=int, default=512)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args(argv)
    if bool(args.tls_cert) != bool(args.tls_key):
        ap.error("TLS certificate and key must be supplied together")
    if args.max_object_bytes <= 0 or args.max_owner_bytes <= 0 or args.max_total_bytes <= 0:
        ap.error("size limits must be positive")
    if args.upload_ttl < 0 or args.failed_ttl < 0:
        ap.error("expiry thresholds must not be negative")
    allowlist = [item.strip() for item in args.registry_allowlist.split(",") if item.strip()]
    limits = Limits(max_archive_bytes=args.max_object_bytes, max_manifest_bytes=8 * 1024 * 1024,
                    max_unpacked_bytes=args.max_unpacked_bytes, max_layer_bytes=args.max_layer_bytes,
                    max_files=args.max_files, max_layers=args.max_layers)
    settings = Settings(
        root=pathlib.Path(args.storage_dir), write_token=read_token(args.write_token_file),
        read_token=read_token(args.read_token_file), limits=limits,
        max_object_bytes=args.max_object_bytes, max_owner_bytes=args.max_owner_bytes,
        max_total_bytes=args.max_total_bytes, upload_ttl=args.upload_ttl, failed_ttl=args.failed_ttl,
        rate_limit=args.rate_limit, rate_burst=args.rate_burst, registry_allowlist=allowlist,
        registry_ca_file=args.registry_ca_file or None, allow_loopback_registry=args.allow_loopback_registry,
        registry_timeout=args.registry_timeout, workers=args.workers)
    settings.validate()
    return settings, args


def main(argv=None) -> int:
    settings, args = parse_args(argv)
    service = ArtifactService(settings)
    server = IngestServer((args.listen, args.port), service)
    if args.tls_cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.tls_cert, args.tls_key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

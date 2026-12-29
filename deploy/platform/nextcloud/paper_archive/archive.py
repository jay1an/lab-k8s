"""Atomic private paper-version archive for the R46 schema-2 handoff.

Only complete queue/<paperId>/v<version> batches with a matching READY file are consumed.
Archive batches are staged on the same filesystem and renamed into place; receipts are written
last and are derived from verified bytes. No queue input is deleted or modified.
"""
from __future__ import annotations
import errno
import fcntl
import hashlib
import json
import os
import pathlib
import re
import shutil
import stat
import tempfile
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone

PAPER_ID = re.compile(r"^[a-f0-9]{32}$")
NUMBER = re.compile(r"^LAB-(\d{4})-(\d+)$")
HASH = re.compile(r"^[a-f0-9]{64}$")
PERSON_UID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,127}$")
RESERVED = {"_归档说明.txt", "_归档元数据.json", "_归档清单.txt", "manifest.json"}
MAX_MANIFEST = 16 * 1024 * 1024
CHUNK = 1024 * 1024
_THREAD_LOCK = threading.Lock()


class ArchiveError(Exception):
    """Rejected input or an unverified archive state."""


def require(ok, message):
    if not ok:
        raise ArchiveError(message)


def sha256_file(path, limit=None):
    total = 0
    digest = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode), "not a regular file: " + str(path))
        while True:
            block = os.read(fd, CHUNK)
            if not block:
                break
            total += len(block)
            if limit is not None and total > limit:
                raise ArchiveError("file too large: " + str(path))
            digest.update(block)
    finally:
        os.close(fd)
    return digest.hexdigest(), total


def atomic_write(path, data, mode=0o440):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
    fd, temp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp, mode)
        os.replace(temp, path)
        directory_fsync(path.parent)
    except BaseException:
        try:
            os.unlink(temp)
        except FileNotFoundError:
            pass
        raise


def directory_fsync(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        return
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def safe_component(part):
    return (isinstance(part, str) and part not in ("", ".", "..") and "/" not in part and
            "\\" not in part and "\x00" not in part and not any(ord(c) < 32 for c in part) and
            unicodedata.normalize("NFC", part) == part)


def safe_relative(value):
    require(isinstance(value, str) and value and not value.startswith("/") and "\\" not in value,
            "invalid relative path")
    parts = value.split("/")
    require(all(safe_component(part) for part in parts), "invalid path component")
    require(not any(part in RESERVED or part.startswith("_归档") for part in parts),
            "reserved archive path")
    return value


def path_key(value):
    return unicodedata.normalize("NFC", value).casefold()


def person(value, field):
    require(isinstance(value, dict), field + " must be a person summary")
    for key in ("uid", "name", "login"):
        require(isinstance(value.get(key), str) and value[key].strip(), field + "." + key + " required")
    require(bool(PERSON_UID.fullmatch(value["uid"])), field + " has unsafe uid")
    return value


def parse_json(raw, what):
    def no_duplicates(pairs):
        result = {}
        for key, val in pairs:
            if key in result:
                raise ArchiveError("duplicate JSON key in " + what)
            result[key] = val
        return result
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=no_duplicates)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ArchiveError("invalid UTF-8 JSON in " + what + ": " + str(exc))
    return value


def validate_manifest(raw, paper_id, version, now=None, require_names=True):
    info = parse_json(raw, "manifest")
    require(isinstance(info, dict), "manifest must be an object")
    require(info.get("schema") == 2, "manifest schema must be 2")
    require(info.get("paperId") == paper_id, "manifest paperId mismatch")
    require(type(info.get("version")) is int and info["version"] == version, "manifest version mismatch")
    require(type(info.get("archiveYear")) is int and 2000 <= info["archiveYear"] <= 2100,
            "invalid archiveYear")
    number = info.get("number")
    match = NUMBER.fullmatch(number) if isinstance(number, str) else None
    require(match is not None, "invalid archive number")
    require(int(match.group(1)) == info["archiveYear"], "number year must equal archiveYear")
    for field in ("owner", "advisor", "approvedBy"):
        person(info.get(field), field)
    require(info["approvedBy"]["uid"] != info["owner"]["uid"], "self approval is not allowed")
    approved_at = info.get("approvedAt")
    require(isinstance(approved_at, str), "approvedAt required")
    try:
        moment = datetime.fromisoformat(approved_at)
    except ValueError:
        raise ArchiveError("invalid approvedAt")
    require(moment.tzinfo is not None, "approvedAt must include timezone")
    current = now or datetime.now(timezone.utc)
    require(moment <= current + __import__("datetime").timedelta(seconds=300), "approval is in the future")
    require(isinstance(info.get("metadata"), dict), "metadata must be an object")
    files = info.get("files")
    require(isinstance(files, list) and files, "files must be a non-empty array")
    seen = {}
    for item in files:
        require(isinstance(item, dict), "file entry must be an object")
        path = safe_relative(item.get("path"))
        key = path_key(path)
        require(key not in seen, "case/Unicode path collision: " + path)
        seen[key] = path
        require(type(item.get("size")) is int and item["size"] >= 0, "invalid file size")
        require(isinstance(item.get("sha256"), str) and HASH.fullmatch(item["sha256"]),
                "invalid file sha256")
    return info, seen


class ArchiveStore:
    def __init__(self, queue_root, archive_root, now=None):
        self.queue_root = pathlib.Path(queue_root)
        self.archive_root = pathlib.Path(archive_root)
        self.now = now

    # ---------- layout / safe directories ----------
    def _ensure(self, path, mode=0o750):
        path = pathlib.Path(path)
        if path.exists() or path.is_symlink():
            require(path.is_dir() and not path.is_symlink() and path.resolve(strict=True) == path,
                    "unsafe archive directory: " + str(path))
            return path
        path.mkdir(parents=True, mode=mode)
        require(path.resolve(strict=True) == path, "unsafe created directory: " + str(path))
        return path

    def _layout(self):
        root = self._ensure(self.archive_root)
        for name in ("by-year", "events", "receipts", "manifests", "index", "failures", "staging", "locked"):
            self._ensure(root / name)
        return root

    def _lock(self):
        root = self._layout()
        lock = root / ".lock"
        handle = open(lock, "a")
        fcntl.flock(handle, fcntl.LOCK_EX)
        return handle

    def batch_path(self, info):
        return (self.archive_root / "by-year" / str(info["archiveYear"]) /
                info["advisor"]["uid"] / info["paperId"] / ("v%d" % info["version"]))

    def receipt_path(self, paper_id, version):
        return self.archive_root / "receipts" / paper_id / ("v%d.json" % version)

    def event_path(self, paper_id, version):
        return self.archive_root / "events" / paper_id / ("v%d.json" % version)

    def manifest_path(self, paper_id, version):
        return self.archive_root / "manifests" / paper_id / ("v%d.json" % version)

    def index_path(self, paper_id):
        return self.archive_root / "index" / (paper_id + ".json")

    def failure_path(self, paper_id, version):
        return self.archive_root / "failures" / paper_id / ("v%d.json" % version)

    # ---------- metadata ----------
    def _load_index(self, paper_id):
        path = self.index_path(paper_id)
        if not path.exists():
            return None
        data = parse_json(path.read_bytes(), "paper index")
        require(data.get("paperId") == paper_id, "index paper mismatch")
        return data

    def _load_number(self, number):
        path = self.archive_root / "numbers.json"
        if not path.exists():
            return None
        data = parse_json(path.read_bytes(), "number index")
        return data.get(number)

    def _save_state(self, index=None, number=None, paper_id=None):
        if index is not None:
            atomic_write(self.index_path(paper_id), (json.dumps(index, ensure_ascii=False, sort_keys=True,
                                                                indent=1) + "\n").encode(), 0o600)
        if number is not None:
            path = self.archive_root / "numbers.json"
            data = parse_json(path.read_bytes(), "number index") if path.exists() else {}
            data.update(number)
            atomic_write(path, (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode(), 0o600)

    def _failure(self, paper_id, version, reason, manifest_sha=None, attempts=1, code="archive_failed", number=None):
        path = self.failure_path(paper_id, version)
        previous = 0
        if path.exists():
            try:
                previous = int(json.loads(path.read_text()).get("attempts", 0))
            except Exception:
                previous = 0
        record = {"schema": 2, "paperId": paper_id, "version": version, "status": "failed",
                  "code": code, "message": str(reason)[:500], "reason": str(reason)[:500],
                  "manifestSha256": manifest_sha, "attempts": max(int(attempts), previous + 1),
                  "at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                  "number": number, "retryable": True}
        atomic_write(path, (json.dumps(record, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode(), 0o440)
        return record

    def _clear_failure(self, paper_id, version):
        path = self.failure_path(paper_id, version)
        if path.exists() and not path.is_symlink():
            path.unlink()

    # ---------- queue scanning ----------
    def scan_queue(self):
        root = self._layout()
        queue = self.queue_root
        if not queue.exists():
            return []
        require(queue.is_dir() and not queue.is_symlink(), "queue root must be a real directory")
        jobs = []
        for paper in sorted(queue.iterdir()):
            if paper.is_symlink() or not paper.is_dir() or not PAPER_ID.fullmatch(paper.name):
                continue
            for version_dir in sorted(paper.iterdir()):
                if version_dir.is_symlink() or not version_dir.is_dir():
                    continue
                match = re.fullmatch(r"v([1-9]\d*)", version_dir.name)
                if not match:
                    continue
                if (version_dir / "READY").exists():
                    jobs.append((paper.name, int(match.group(1)), version_dir))
        return jobs

    def process_queue(self):
        with _THREAD_LOCK:
            return self._process_queue_locked()

    def _process_queue_locked(self):
        handle = self._lock()
        try:
            results = {"archived": 0, "idempotent": 0, "failed": 0, "items": []}
            for paper_id, version, directory in self.scan_queue():
                try:
                    result = self.process_one(paper_id, version, directory)
                    if result in ("archived", "idempotent"):
                        self._clear_failure(paper_id, version)
                    results[result] += 1
                    results["items"].append({"paperId": paper_id, "version": version, "result": result})
                except Exception as exc:
                    results["failed"] += 1
                    actual_version = int(getattr(exc, "version", version))
                    manifest_sha = getattr(exc, "manifest_sha", None)
                    number = getattr(exc, "number", None)
                    code = getattr(exc, "code", "archive_failed")
                    results["items"].append({"paperId": paper_id, "version": actual_version,
                                             "result": "failed", "reason": str(exc)[:300],
                                             "manifestSha256": manifest_sha})
                    self._failure(paper_id, actual_version, str(exc), manifest_sha=manifest_sha,
                                  number=number, code=code)
            return results
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
            handle.close()

    # ---------- source scanning / batch verification ----------
    def _source_tree(self, source_dir, info, manifest_paths):
        require(source_dir.is_dir() and not source_dir.is_symlink(), "queue files directory missing")
        found = {}
        dirs = []
        seen = {}
        for current, dirnames, filenames in os.walk(source_dir, followlinks=False):
            current_path = pathlib.Path(current)
            rel_root = current_path.relative_to(source_dir)
            for name in list(dirnames):
                path = current_path / name
                info_stat = os.lstat(path)
                require(not stat.S_ISLNK(info_stat.st_mode) and stat.S_ISDIR(info_stat.st_mode),
                        "symlink or special directory in queue")
                rel = str(rel_root / name) if str(rel_root) != "." else name
                rel = safe_relative(rel)
                key = path_key(rel)
                require(key not in seen, "duplicate/case-colliding directory")
                seen[key] = rel
                dirs.append(rel)
            for name in filenames:
                path = current_path / name
                info_stat = os.lstat(path)
                require(stat.S_ISREG(info_stat.st_mode) and not stat.S_ISLNK(info_stat.st_mode),
                        "symlink or special file in queue")
                rel = str(rel_root / name) if str(rel_root) != "." else name
                rel = safe_relative(rel)
                key = path_key(rel)
                require(key not in seen, "case/Unicode path collision: " + rel)
                seen[key] = rel
                found[rel] = path
        expected = {entry["path"] for entry in info["files"]}
        require(set(found) == expected, "queue files do not match manifest file list")
        for entry in info["files"]:
            path = found[entry["path"]]
            digest, size = sha256_file(path)
            require(size == entry["size"], "file size mismatch: " + entry["path"])
            require(digest == entry["sha256"], "file sha256 mismatch: " + entry["path"])
            require(os.lstat(path).st_nlink == 1, "hardlinked queue file refused: " + entry["path"])
        return found, dirs

    def _empty_dirs(self, dirs, files):
        empty = []
        for directory in dirs:
            prefix = directory + "/"
            if not any(path.startswith(prefix) for path in files):
                empty.append(directory)
        return sorted(empty)

    def _verify_batch(self, batch, info, expected_raw=None):
        require(batch.is_dir() and not batch.is_symlink(), "archive batch missing")
        # READY and receipts bind the original bytes, including whitespace.
        # On export the protected copy is authoritative. First publication
        # and recovery instead supply their already authenticated input.
        if expected_raw is None:
            protected = self.manifest_path(info["paperId"], info["version"])
            require(protected.is_file() and not protected.is_symlink(), "protected manifest missing")
            expected_raw = protected.read_bytes()
        manifest = batch / "manifest.json"
        require(manifest.is_file() and not manifest.is_symlink(), "batch manifest missing")
        raw = manifest.read_bytes()
        require(raw == expected_raw, "batch manifest bytes differ")
        parsed, paths = validate_manifest(raw, info["paperId"], info["version"], self.now, require_names=True)
        require(parsed == info, "batch manifest differs from manifest")
        found = {}
        for current, dirnames, filenames in os.walk(batch, followlinks=False):
            current_path = pathlib.Path(current)
            for name in dirnames:
                require(not os.path.islink(current_path / name), "symlink directory in archive")
            for name in filenames:
                path = current_path / name
                require(not os.path.islink(path) and os.path.isfile(path), "special file in archive")
                found[str(path.relative_to(batch))] = path
        require(set(found) == set(paths.values()) | RESERVED, "archive inventory differs from manifest")
        for entry in info["files"]:
            path = found.get(entry["path"])
            require(path is not None, "archived file missing: " + entry["path"])
            digest, size = sha256_file(path)
            require(size == entry["size"] and digest == entry["sha256"], "archived file mismatch: " + entry["path"])
        return parsed

    # ---------- archive one version ----------
    def _write_batch(self, stage, info, raw_manifest, found, dirs):
        stage.mkdir(mode=0o750)
        for directory in dirs:
            target = stage / directory
            target.mkdir(parents=True, exist_ok=True, mode=0o750)
        for entry in info["files"]:
            source = found[entry["path"]]
            target = stage / entry["path"]
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
            fd_in = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                with os.fdopen(fd_in, "rb") as src, open(target, "xb") as dst:
                    digest = hashlib.sha256()
                    total = 0
                    while True:
                        block = src.read(CHUNK)
                        if not block:
                            break
                        total += len(block)
                        digest.update(block)
                        dst.write(block)
                    dst.flush()
                    os.fsync(dst.fileno())
                require(total == entry["size"] and digest.hexdigest() == entry["sha256"],
                        "source changed during archive: " + entry["path"])
                os.chmod(target, 0o440)
            except BaseException:
                try:
                    target.unlink()
                except FileNotFoundError:
                    pass
                raise
        metadata = {"schema": 2, "paperId": info["paperId"], "version": info["version"],
                    "number": info["number"], "archiveYear": info["archiveYear"],
                    "owner": info["owner"], "advisor": info["advisor"], "approvedBy": info["approvedBy"],
                    "approvedAt": info["approvedAt"], "metadata": info["metadata"],
                    "files": info["files"], "emptyDirectories": self._empty_dirs(dirs, {e["path"] for e in info["files"]}),
                    "generatedAt": datetime.now(timezone.utc).isoformat()}
        (stage / "_归档元数据.json").write_bytes((json.dumps(metadata, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode())
        (stage / "manifest.json").write_bytes(raw_manifest)
        (stage / "_归档清单.txt").write_text("".join(
            entry["sha256"] + "  " + entry["path"] + "\n" for entry in sorted(info["files"], key=lambda x: x["path"])), encoding="utf-8")
        description = ["论文归档说明", "编号：" + info["number"], "论文ID：" + info["paperId"],
                       "版本：" + str(info["version"]), "首次归档年：" + str(info["archiveYear"]),
                       "提交人：" + info["owner"]["name"] + " (" + info["owner"]["uid"] + ")",
                       "导师：" + info["advisor"]["name"] + " (" + info["advisor"]["uid"] + ")",
                       "审批人：" + info["approvedBy"]["name"] + " (" + info["approvedBy"]["uid"] + ")",
                       "审批时间：" + info["approvedAt"], "文件数：" + str(len(info["files"])),
                       "总字节：" + str(sum(entry["size"] for entry in info["files"])),
                       "空目录：" + (", ".join(metadata["emptyDirectories"]) or "无"),
                       "说明：", "本目录为只读归档；回执与备份状态分别记录。", ""]
        (stage / "_归档说明.txt").write_text("\n".join(description), encoding="utf-8")
        for path in stage.rglob("*"):
            if path.is_dir():
                os.chmod(path, 0o750)
        for name in ("_归档元数据.json", "manifest.json", "_归档清单.txt", "_归档说明.txt"):
            os.chmod(stage / name, 0o440)
        directory_fsync(stage)

    def _existing_receipt(self, paper_id, version):
        path = self.receipt_path(paper_id, version)
        if not path.exists():
            return None
        try:
            return parse_json(path.read_bytes(), "receipt")
        except Exception:
            return None

    def process_one(self, paper_id, version, directory):
        ready_path = directory / "READY"
        require(ready_path.is_file() and not ready_path.is_symlink(), "READY missing")
        raw_ready = ready_path.read_bytes()
        manifest_path = directory / "manifest.json"
        require(manifest_path.is_file() and not manifest_path.is_symlink(), "manifest missing")
        raw_manifest = manifest_path.read_bytes()
        require(len(raw_manifest) <= MAX_MANIFEST, "manifest too large")
        ready = raw_ready.decode("ascii", errors="strict")
        manifest_sha = hashlib.sha256(raw_manifest).hexdigest()
        require(ready == manifest_sha + "\n", "READY does not match manifest bytes")
        # A validated READY binds even a rejected manifest to this exact submission.
        # Never attribute mismatched or unreadable queue bytes to a paper.
        info = None
        try:
            info, paths = validate_manifest(raw_manifest, paper_id, version, self.now)
            found, dirs = self._source_tree(directory / "files", info, paths)
            batch = self.batch_path(info)
            index = self._load_index(paper_id)
            number_owner = self._load_number(info["number"])
            if number_owner is not None and number_owner != paper_id:
                raise ArchiveError("archive number already belongs to another paper")
            if index:
                require(index.get("number") == info["number"] and index.get("archiveYear") == info["archiveYear"],
                        "number/archiveYear changed for existing paper")
                versions = index.get("versions", {})
                existing = versions.get(str(version))
                if existing:
                    require(existing.get("manifestSha256") == manifest_sha,
                            "same version with different manifest")
                    self._verify_batch(batch, info, raw_manifest)
                    self._ensure_derived(info, raw_manifest, batch, index)
                    return "idempotent"
                require(version > max([int(key) for key in versions] or [0]),
                        "new version must be greater than the latest archived version")
            else:
                existing_batches = list((self.archive_root / "by-year").glob(
                    "*/%s/%s/v%d" % (info["advisor"]["uid"], paper_id, version)))
                require(not existing_batches or existing_batches == [batch],
                        "ambiguous archive batch")
            if batch.exists():
                self._verify_batch(batch, info, raw_manifest)
                self._ensure_derived(info, raw_manifest, batch, index)
                return "idempotent" if index else "archived"
            # stage and atomically publish the complete batch
            parent = batch.parent
            self._ensure(parent.parent, 0o750)
            self._ensure(parent, 0o750)
            stage = pathlib.Path(tempfile.mkdtemp(prefix=".batch-", dir=self.archive_root / "staging"))
            try:
                # remove the empty staging directory created by mkdtemp and rebuild as archive batch
                stage.rmdir()
                self._write_batch(stage, info, raw_manifest, found, dirs)
                require(not os.path.lexists(batch), "archive batch appeared concurrently")
                os.rename(stage, batch)
                directory_fsync(parent)
            except BaseException:
                if stage.exists():
                    shutil.rmtree(stage, ignore_errors=True)
                raise
            self._verify_batch(batch, info, raw_manifest)
            self._ensure_derived(info, raw_manifest, batch, index)
            return "archived"
        except Exception as exc:
            if not hasattr(exc, "manifest_sha"):
                exc.manifest_sha = manifest_sha
                exc.version = version
                if info is None:
                    exc.code = "invalid_manifest"
                else:
                    exc.number = info["number"]
            raise

    def _archived_at_candidates(self, paper_id, version, batch, index):
        candidates = []
        def take(value):
            if isinstance(value, str):
                try:
                    moment = datetime.fromisoformat(value)
                    if moment.tzinfo is not None and moment.utcoffset() == timedelta(0) and moment <= datetime.now(timezone.utc) + timedelta(seconds=300):
                        candidates.append(moment.astimezone(timezone.utc))
                except ValueError:
                    pass
        for path in (self.receipt_path(paper_id, version), self.event_path(paper_id, version)):
            if path.exists():
                try:
                    data = json.loads(path.read_text())
                    take(data.get("archivedAt"))
                except Exception:
                    pass
            if candidates:
                return candidates[0]
        if index:
            take((index.get("versions", {}).get(str(version)) or {}).get("archivedAt"))
        if candidates:
            return candidates[0]
        meta = batch / "_归档元数据.json"
        if meta.exists():
            try:
                take(json.loads(meta.read_text()).get("generatedAt"))
            except Exception:
                pass
        return candidates[0] if candidates else datetime.now(timezone.utc)

    def _quarantine(self, path, label):
        if not path.exists() or path.is_symlink():
            return None
        quarantine = self.archive_root / "quarantine" / label
        quarantine.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
        target = quarantine / (path.name + "." + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
        if target.exists():
            target = target.with_name(target.name + "-" + str(time.time_ns()))
        os.replace(path, target)
        os.chmod(target, 0o440)
        return str(target)

    def _expected_receipt(self, info, raw_manifest, archived_at):
        manifest_sha = hashlib.sha256(raw_manifest).hexdigest()
        return {"schema": 2, "paperId": info["paperId"], "version": info["version"],
                "number": info["number"], "manifestSha256": manifest_sha,
                "archivedAt": archived_at.isoformat(timespec="microseconds"),
                "fileCount": len(info["files"]), "totalBytes": sum(entry["size"] for entry in info["files"]),
                "status": "archived"}

    def _valid_receipt(self, receipt, info, raw_manifest, now=None):
        if not isinstance(receipt, dict):
            return False, "receipt is not an object"
        required = {"schema": 2, "paperId": info["paperId"], "version": info["version"],
                    "number": info["number"], "manifestSha256": hashlib.sha256(raw_manifest).hexdigest(),
                    "fileCount": len(info["files"]), "totalBytes": sum(e["size"] for e in info["files"]),
                    "status": "archived"}
        for key, expected in required.items():
            if receipt.get(key) != expected:
                return False, "receipt field differs: " + key
        value = receipt.get("archivedAt")
        if not isinstance(value, str):
            return False, "receipt archivedAt missing"
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            return False, "receipt archivedAt invalid"
        if moment.tzinfo is None or moment.utcoffset() != timedelta(0):
            return False, "receipt archivedAt must be UTC with offset"
        current = now or datetime.now(timezone.utc)
        try:
            approved = datetime.fromisoformat(info["approvedAt"])
        except ValueError:
            return False, "approvedAt invalid"
        if moment > current + timedelta(seconds=300) or moment < approved:
            return False, "receipt archivedAt outside valid range"
        return True, moment

    def _ensure_derived(self, info, raw_manifest, batch, index):
        paper_id, version = info["paperId"], info["version"]
        archived_at = self._archived_at_candidates(paper_id, version, batch, index)
        expected_receipt = self._expected_receipt(info, raw_manifest, archived_at)
        # Protected manifest is derived from the verified batch; preserve damaged evidence.
        manifest_file = self.manifest_path(paper_id, version)
        if manifest_file.exists() and manifest_file.read_bytes() != raw_manifest:
            self._quarantine(manifest_file, "manifests")
        if not manifest_file.exists():
            atomic_write(manifest_file, raw_manifest, 0o440)
        event = {"schema": 2, "event": "archive", "paperId": paper_id, "version": version,
                 "number": info["number"], "archiveYear": info["archiveYear"],
                 "manifestSha256": expected_receipt["manifestSha256"],
                 "archivedAt": expected_receipt["archivedAt"], "fileCount": len(info["files"]),
                 "totalBytes": expected_receipt["totalBytes"]}
        event_path = self.event_path(paper_id, version)
        event_ok = False
        if event_path.exists():
            try:
                old_event = parse_json(event_path.read_bytes(), "event")
                event_ok = old_event == event
            except Exception:
                event_ok = False
            if not event_ok:
                self._quarantine(event_path, "events")
        if not event_path.exists() or not event_ok:
            atomic_write(event_path, (json.dumps(event, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode(), 0o440)
        receipt_path = self.receipt_path(paper_id, version)
        if receipt_path.exists():
            try:
                old_receipt = parse_json(receipt_path.read_bytes(), "receipt")
            except Exception:
                old_receipt = None
            valid, _ = self._valid_receipt(old_receipt, info, raw_manifest)
            if not valid:
                self._quarantine(receipt_path, "receipts")
            elif old_receipt != expected_receipt:
                # archivedAt is the only field allowed to differ while preserving the original time
                if old_receipt.get("archivedAt") != expected_receipt["archivedAt"]:
                    self._quarantine(receipt_path, "receipts")
                else:
                    expected_receipt = old_receipt
        if not receipt_path.exists():
            atomic_write(receipt_path, (json.dumps(expected_receipt, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode(), 0o440)
        if index is None:
            index = {"schema": 2, "paperId": paper_id, "number": info["number"],
                     "archiveYear": info["archiveYear"], "versions": {}}
        # Preserve the earliest recorded archive time for this version.
        prior = None
        for source in (self._load_index(paper_id), index):
            if source:
                prior = (source.get("versions", {}).get(str(version)) or {}).get("archivedAt")
                if prior:
                    break
        if prior:
            try:
                prior_dt = datetime.fromisoformat(prior)
                if prior_dt.tzinfo is not None and prior_dt.utcoffset() == timedelta(0):
                    expected_receipt["archivedAt"] = prior
            except ValueError:
                pass
        index.setdefault("versions", {})[str(version)] = {
            "manifestSha256": expected_receipt["manifestSha256"], "advisorUid": info["advisor"]["uid"],
            "batch": str(batch.relative_to(self.archive_root)), "archivedAt": expected_receipt["archivedAt"]}
        index["latestVersion"] = max([int(key) for key in index["versions"]])
        # Rewrite receipt only if its chosen archivedAt differs from existing.
        if receipt_path.exists():
            current = parse_json(receipt_path.read_bytes(), "receipt")
            if current != expected_receipt:
                self._quarantine(receipt_path, "receipts")
                atomic_write(receipt_path, (json.dumps(expected_receipt, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode(), 0o440)
        else:
            atomic_write(receipt_path, (json.dumps(expected_receipt, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode(), 0o440)
        self._save_state(index, {info["number"]: paper_id}, paper_id)

    # ---------- verification / receipt rebuild ----------
    @staticmethod
    def _batch_identity(batch):
        parts = batch.relative_to(batch.parents[3]).parts if False else None
        return None

    def _iter_batches(self):
        root = self.archive_root / "by-year"
        if not root.exists():
            return []
        return [p for p in sorted(root.glob("*/*/*/v*")) if p.is_dir() and not p.is_symlink()]

    def verify_archive(self):
        with _THREAD_LOCK:
            return self._verify_archive_locked()

    def _verify_archive_locked(self):
        handle = self._lock()
        try:
            problems = []
            seen = set()
            checked = 0
            for batch in self._iter_batches():
                checked += 1
                try:
                    manifest = batch / "manifest.json"
                    require(manifest.is_file() and not manifest.is_symlink(), "batch manifest missing")
                    raw = manifest.read_bytes()
                    paper_id = batch.parent.name
                    version = int(batch.name[1:])
                    info, _ = validate_manifest(raw, paper_id, version, self.now)
                    require(self.batch_path(info) == batch, "batch path does not match manifest")
                    self._verify_batch(batch, info, raw)
                    protected = self.manifest_path(paper_id, version)
                    require(protected.is_file() and not protected.is_symlink() and protected.read_bytes() == raw,
                            "protected manifest missing or differs")
                    index = self._load_index(paper_id)
                    require(index is not None, "paper index missing")
                    entry = (index.get("versions") or {}).get(str(version))
                    require(entry is not None and entry.get("manifestSha256") == hashlib.sha256(raw).hexdigest()
                            and entry.get("advisorUid") == info["advisor"]["uid"]
                            and entry.get("batch") == str(batch.relative_to(self.archive_root)),
                            "index entry differs")
                    event_path = self.event_path(paper_id, version)
                    require(event_path.is_file() and not event_path.is_symlink(), "event missing")
                    event = parse_json(event_path.read_bytes(), "event")
                    require(event.get("schema") == 2 and event.get("event") == "archive" and
                            event.get("paperId") == paper_id and event.get("version") == version and
                            event.get("number") == info["number"] and event.get("archiveYear") == info["archiveYear"] and
                            event.get("manifestSha256") == hashlib.sha256(raw).hexdigest() and
                            event.get("fileCount") == len(info["files"]) and
                            event.get("totalBytes") == sum(e["size"] for e in info["files"]),
                            "event fields differ")
                    receipt = self._existing_receipt(paper_id, version)
                    valid, moment = self._valid_receipt(receipt, info, raw, self.now)
                    require(valid, "receipt invalid: " + str(moment))
                    for label, stamp in (("event", event.get("archivedAt")), ("index", entry.get("archivedAt"))):
                        require(isinstance(stamp, str), label + " archivedAt missing")
                        m = datetime.fromisoformat(stamp)
                        require(m.tzinfo is not None and m.utcoffset() == timedelta(0) and m == moment,
                                label + " archivedAt differs from receipt")
                    seen.add((paper_id, version))
                except Exception as exc:
                    problems.append({"path": str(batch), "error": str(exc)[:300]})
            # Every derived record must have a verified canonical batch.
            for path in sorted((self.archive_root / "manifests").glob("*/*.json")):
                try:
                    key = (path.parent.name, int(path.stem[1:]))
                    require(key in seen, "orphan protected manifest")
                except Exception as exc:
                    problems.append({"path": str(path), "error": str(exc)[:300]})
            for folder, label in (("receipts", "orphan receipt"), ("events", "orphan event"),
                                  ("index", "orphan index")):
                for path in sorted((self.archive_root / folder).glob("**/*")):
                    if not path.is_file() or path.suffix not in (".json",):
                        continue
                    try:
                        if folder == "events":
                            key = (path.parent.name, int(path.stem[1:]))
                            require(key in seen, label)
                        elif folder == "receipts":
                            key = (path.parent.name, int(path.stem[1:]))
                            require(key in seen, label)
                        else:
                            data = parse_json(path.read_bytes(), "index")
                            for version in (data.get("versions") or {}):
                                require((path.stem, int(version)) in seen, label)
                    except Exception as exc:
                        problems.append({"path": str(path), "error": str(exc)[:300]})
            return {"checked": checked, "problems": problems, "ok": not problems}
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
            handle.close()

    def rebuild_receipts(self):
        with _THREAD_LOCK:
            return self._rebuild_receipts_locked()

    def _rebuild_receipts_locked(self):
        handle = self._lock()
        try:
            rebuilt = 0
            problems = []
            for batch in self._iter_batches():
                try:
                    path = batch / "manifest.json"
                    require(path.is_file() and not path.is_symlink(), "batch manifest missing")
                    raw = path.read_bytes()
                    paper_id = batch.parent.name
                    version = int(batch.name[1:])
                    info, _ = validate_manifest(raw, paper_id, version, self.now)
                    require(self.batch_path(info) == batch, "batch path does not match manifest")
                    self._verify_batch(batch, info, raw)
                    index = None
                    try:
                        index = self._load_index(paper_id)
                    except Exception:
                        bad_index = self.index_path(paper_id)
                        if bad_index.exists():
                            self._quarantine(bad_index, "index")
                    # For a corrupt index, reconstruct from all verified batches for this paper.
                    if index is None:
                        index = {"schema": 2, "paperId": paper_id, "number": info["number"],
                                 "archiveYear": info["archiveYear"], "versions": {}}
                    self._ensure_derived(info, raw, batch, index)
                    rebuilt += 1
                except Exception as exc:
                    problems.append({"path": str(batch), "error": str(exc)[:300]})
            return {"rebuilt": rebuilt, "problems": problems, "ok": not problems}
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
            handle.close()

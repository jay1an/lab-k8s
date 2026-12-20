"""Chunked authenticated-encryption backup/restore for one exchange binding.

AES-256-GCM is provided by the reviewed `cryptography` library; no custom cipher. Backup
bundles contain only encrypted chunks and an encrypted manifest; identity, relative file names
and file contents are not stored in clear. The key is supplied separately (32 bytes).
"""
from __future__ import annotations
import hashlib, json, os, pathlib, shutil, tempfile, time
from datetime import datetime, timedelta, timezone
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
try:
    from . import contract
except ImportError:
    import contract

MAGIC_META = b"LXM1"
MAGIC_CHUNK = b"LXC1"
CHUNK = 1024 * 1024
INCOMPLETE_SUFFIXES = (".part", ".tmp", ".lock", ".partial")
INCOMPLETE_MARKERS = (".exchange-incomplete", ".uploading")

def require(ok, msg):
    if not ok: raise contract.ExchangeError(msg)

def safe_rel(value):
    require(isinstance(value, str) and value and not value.startswith("/") and "\\" not in value and "\x00" not in value, "unsafe path")
    require(all(p not in ("", ".", "..") for p in value.split("/")), "unsafe path")
    return value

class Vault:
    def __init__(self, root, key):
        self.root = pathlib.Path(root)
        require(isinstance(key, (bytes, bytearray)) and len(key) == 32, "32-byte key required")
        self.key = bytes(key)

    def _sid_dir(self, sid):
        require(isinstance(sid, str) and contract.HEX32.fullmatch(sid), "invalid storage_id")
        return self.root / sid

    def _bundle(self, sid, snapshot):
        require(isinstance(snapshot, str) and snapshot and "/" not in snapshot and ".." not in snapshot, "invalid snapshot")
        return self._sid_dir(sid) / (snapshot + ".bundle")

    def _enc(self, data, aad):
        nonce = os.urandom(12)
        return nonce + AESGCM(self.key).encrypt(nonce, data, aad)

    def _dec(self, blob, aad):
        require(isinstance(blob, (bytes, bytearray)) and len(blob) > 12, "short ciphertext")
        try:
            return AESGCM(self.key).decrypt(bytes(blob[:12]), bytes(blob[12:]), aad)
        except Exception:
            raise contract.ExchangeError("authentication failed/wrong key/corrupt backup")

    def _manifest(self, bundle):
        require(bundle.is_dir() and not bundle.is_symlink(), "snapshot bundle missing")
        path = bundle / "manifest.enc"
        require(path.is_file() and not path.is_symlink(), "encrypted manifest missing")
        raw = path.read_bytes()
        require(raw[:4] == MAGIC_META, "manifest magic")
        data = self._dec(raw[4:], b"lab-exchange-manifest-v1")
        try: manifest = json.loads(data.decode("utf-8"))
        except Exception: raise contract.ExchangeError("manifest invalid")
        require(isinstance(manifest, dict) and manifest.get("schema") == 2, "manifest schema")
        return manifest

    def _scan(self, source):
        files = []
        def onerror(err): raise err
        for current, dirs, names in os.walk(source, followlinks=False, onerror=onerror):
            cp = pathlib.Path(current); rel = cp.relative_to(source)
            for d in dirs:
                require(not (cp / d).is_symlink(), "source symlink directory refused")
            for name in names:
                p = cp / name
                require(not p.is_symlink() and p.is_file(), "source special/symlink file refused")
                relpath = str(rel / name) if str(rel) != "." else name
                safe_rel(relpath)
                require(not name.endswith(INCOMPLETE_SUFFIXES) and name not in INCOMPLETE_MARKERS and
                        not (source / ".exchange-incomplete").exists(), "incomplete upload/source marker present")
                files.append((relpath, p))
        return sorted(files)

    def backup(self, binding, source, snapshot, source_state="stopped", allow_disabled=False):
        contract.validate_binding(binding)
        require(binding["enabled"] is True or allow_disabled is True, "disabled binding cannot create a backup without retained-volume evidence")
        require(source_state in ("readonly", "stopped", "snapshot"), "source must be a controlled read-only snapshot or explicitly stopped")
        source = pathlib.Path(source)
        require(source.is_dir() and not source.is_symlink(), "source directory required")
        target = self._bundle(binding["storage_id"], snapshot)
        require(not target.exists() and not target.is_symlink(), "snapshot already exists")
        sid_dir = self._sid_dir(binding["storage_id"]); sid_dir.mkdir(parents=True, mode=0o750, exist_ok=True)
        stage = pathlib.Path(tempfile.mkdtemp(prefix=".backup-", dir=sid_dir))
        try:
            stage.rmdir(); stage.mkdir(mode=0o750); chunks = stage / "chunks"; chunks.mkdir(mode=0o750)
            files = []
            for rel, path in self._scan(source):
                h = hashlib.sha256(); size = 0; chunk_rows = []
                with open(path, "rb") as src:
                    index = 0
                    while True:
                        block = src.read(CHUNK)
                        if not block: break
                        h.update(block); size += len(block)
                        name = os.urandom(16).hex() + ".chunk"
                        blob = self._enc(block, b"lab-exchange-chunk-v1")
                        enc_hash = hashlib.sha256(blob).hexdigest()
                        (chunks / name).write_bytes(blob); os.chmod(chunks / name, 0o440)
                        chunk_rows.append({"name": name, "size": len(block), "sha256": enc_hash, "index": index})
                        index += 1
                if size == 0:
                    # record an empty file with zero chunks; restore creates it
                    pass
                files.append({"path": rel, "size": size, "sha256": h.hexdigest(), "chunks": chunk_rows})
            manifest = {"schema": 2, "binding": binding, "snapshot": snapshot, "source_state": source_state,
                        "created_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                        "files": files, "total_bytes": sum(f["size"] for f in files),
                        "chunk_size": CHUNK}
            raw = self._enc(json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode(), b"lab-exchange-manifest-v1")
            (stage / "manifest.enc").write_bytes(MAGIC_META + raw); os.chmod(stage / "manifest.enc", 0o440)
            os.rename(stage, target)
            self._prune(binding["storage_id"])
            return {"snapshot": snapshot, "bundle": str(target), "files": len(files),
                    "bytes": manifest["total_bytes"], "verified": True}
        except BaseException:
            shutil.rmtree(stage, ignore_errors=True); raise

    def _prune(self, sid):
        bundles = sorted(self._sid_dir(sid).glob("*.bundle"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in bundles[14:]:
            try:
                self._manifest(old)
            except Exception:
                continue
            shutil.rmtree(old, ignore_errors=True)

    def restore(self, binding, snapshot, target, explicit=False, authorized=False, allow_disabled=False):
        contract.validate_binding(binding)
        require(binding["enabled"] is True or allow_disabled is True, "current binding is disabled/not authorized")
        bundle = self._bundle(binding["storage_id"], snapshot)
        manifest = self._manifest(bundle)
        old = manifest.get("binding")
        require(isinstance(old, dict), "manifest binding missing")
        for key in ("storage_id", "coder_uuid", "nc_uid", "posix_uid"):
            require(old.get(key) == binding.get(key), "restore identity/wrong-person mismatch: " + key)
        if old.get("generation") != binding.get("generation"):
            require(explicit is True and authorized is True, "historical generation requires explicit current authorization")
        rows = manifest.get("files")
        require(isinstance(rows, list) and all(isinstance(r, dict) for r in rows), "manifest files missing")
        seen_paths = set(); total = 0
        chunk_dir = bundle / "chunks"
        require(chunk_dir.is_dir() and not chunk_dir.is_symlink(), "chunk directory missing")
        actual_chunks = {p.name for p in chunk_dir.iterdir() if p.is_file() and not p.is_symlink()}
        expected_chunks = set()
        for row in rows:
            path = safe_rel(row.get("path"))
            require(path not in seen_paths, "duplicate manifest path")
            seen_paths.add(path)
            require(type(row.get("size")) is int and row["size"] >= 0, "file size invalid")
            require(isinstance(row.get("sha256"), str) and len(row["sha256"]) == 64, "file digest invalid")
            total += row["size"]
            chunks = row.get("chunks")
            require(isinstance(chunks, list), "file chunks missing")
            indices = [c.get("index") for c in chunks if isinstance(c, dict)]
            require(all(type(i) is int for i in indices) and sorted(indices) == list(range(len(chunks))), "chunk order/index invalid")
            for c in chunks:
                require(isinstance(c.get("name"), str) and "/" not in c["name"] and c["name"] not in expected_chunks, "chunk name invalid/duplicate")
                expected_chunks.add(c["name"])
        require(actual_chunks == expected_chunks and len(actual_chunks) == len(expected_chunks), "missing/extra/duplicate chunks")
        require(manifest.get("total_bytes") == total and type(manifest.get("total_bytes")) is int, "manifest total mismatch")
        target = pathlib.Path(target)
        require(not target.exists() and not target.is_symlink(), "restore target exists/overwrite refused")
        parent = target.parent
        require(parent.exists() and not parent.is_symlink(), "restore parent invalid")
        stage = pathlib.Path(tempfile.mkdtemp(prefix=".restore-", dir=parent))
        try:
            stage.rmdir(); stage.mkdir(mode=0o750)
            for row in rows:
                out = stage / row["path"]; out.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
                h = hashlib.sha256(); size = 0
                with open(out, "xb") as dst:
                    for c in row["chunks"]:
                        blob = (chunk_dir / c["name"]).read_bytes()
                        require(hashlib.sha256(blob).hexdigest() == c.get("sha256"), "chunk digest mismatch")
                        plain = self._dec(blob, b"lab-exchange-chunk-v1")
                        require(len(plain) <= CHUNK, "chunk size")
                        h.update(plain); size += len(plain); dst.write(plain)
                    dst.flush(); os.fsync(dst.fileno())
                require(size == row["size"] and h.hexdigest() == row["sha256"], "restored file digest mismatch")
            os.rename(stage, target)
            return {"target": str(target), "files": len(rows), "bytes": total, "verified": True}
        except BaseException:
            shutil.rmtree(stage, ignore_errors=True); raise

    def status(self, sid, now=None):
        require(isinstance(sid, str) and contract.HEX32.fullmatch(sid), "storage_id")
        bundles = sorted(self._sid_dir(sid).glob("*.bundle"), key=lambda p: p.stat().st_mtime, reverse=True) if self._sid_dir(sid).is_dir() else []
        if not bundles:
            return {"verified": False, "reason": "no verified backup", "retained": 0, "stale": True}
        latest = bundles[0]
        age = (now or time.time()) - latest.stat().st_mtime
        try:
            self._manifest(latest)
        except Exception:
            return {"verified": False, "reason": "latest backup unreadable", "retained": len(bundles), "stale": True}
        return {"verified": age <= 30 * 3600, "stale": age > 30 * 3600, "retained": len(bundles),
                "latest": latest.name, "age_hours": round(age / 3600, 2),
                "last_success_at": datetime.fromtimestamp(latest.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"),
                "reason": "" if age <= 30 * 3600 else "older than 30 hours"}

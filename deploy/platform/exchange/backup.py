"""Per-binding exchange backup/restore; metadata is outside the payload tree."""
from __future__ import annotations
import hashlib, json, os, pathlib, shutil, tempfile
try:
    from .contract import ExchangeError, require, validate_binding, HEX32
except ImportError:
    from contract import ExchangeError, require, validate_binding, HEX32

def digest_file(path):
    h = hashlib.sha256(); total = 0
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block); total += len(block)
    return h.hexdigest(), total

def safe_path(value):
    require(isinstance(value, str) and value and not value.startswith("/") and "\\" not in value and "\x00" not in value, "unsafe manifest path")
    parts = value.split("/")
    require(all(p not in ("", ".", "..") for p in parts), "unsafe manifest path")
    return value

class Vault:
    def __init__(self, root):
        self.root = pathlib.Path(root)
    def _base(self, sid, snapshot):
        require(isinstance(sid, str) and HEX32.fullmatch(sid), "invalid storage_id")
        require(isinstance(snapshot, str) and snapshot and "/" not in snapshot and ".." not in snapshot, "invalid snapshot")
        return self.root / sid, snapshot
    def _meta(self, sid, snapshot):
        base, snap = self._base(sid, snapshot)
        return base / (snap + ".manifest.json")
    def _payload(self, sid, snapshot):
        base, snap = self._base(sid, snapshot)
        return base / snap
    def backup(self, binding, source, snapshot):
        validate_binding(binding); source = pathlib.Path(source)
        require(source.is_dir() and not source.is_symlink(), "source must be a real directory")
        target = self._payload(binding["storage_id"], snapshot); meta = self._meta(binding["storage_id"], snapshot)
        require(not target.exists() and not meta.exists(), "snapshot already exists")
        if not target.parent.exists():
            target.parent.mkdir(parents=True, mode=0o750)
        stage = pathlib.Path(tempfile.mkdtemp(prefix=".backup-", dir=target.parent))
        meta_stage = None
        try:
            stage.rmdir(); stage.mkdir(mode=0o750)
            rows = []
            def onerror(err):
                raise err
            for current, dirs, files in os.walk(source, followlinks=False, onerror=onerror):
                cp = pathlib.Path(current); rel = cp.relative_to(source)
                for d in dirs:
                    require(not (cp / d).is_symlink(), "symlink directory refused")
                for name in files:
                    p = cp / name
                    require(not p.is_symlink() and p.is_file(), "special/symlink file refused")
                    relpath = str(rel / name) if str(rel) != "." else name
                    out = stage / relpath; out.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
                    with open(p, "rb") as src, open(out, "xb") as dst:
                        h = hashlib.sha256(); total = 0
                        for block in iter(lambda: src.read(1024 * 1024), b""):
                            dst.write(block); h.update(block); total += len(block)
                        dst.flush(); os.fsync(dst.fileno())
                    rows.append({"path": relpath, "size": total, "sha256": h.hexdigest()})
            manifest = {"schema": 2, "binding": binding, "source": "exchange", "snapshot": snapshot,
                        "files": rows, "total_bytes": sum(r["size"] for r in rows)}
            meta_stage = target.parent / (".meta-" + snapshot + "-" + os.urandom(4).hex())
            meta_stage.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=1) + "\n")
            os.rename(stage, target)
            os.rename(meta_stage, meta)
            return {"snapshot": str(target), "manifest": str(meta), "binding": binding,
                    "files": len(rows), "bytes": manifest["total_bytes"]}
        except BaseException:
            shutil.rmtree(stage, ignore_errors=True)
            if meta_stage and meta_stage.exists(): meta_stage.unlink()
            raise
    def restore(self, binding, snapshot, target):
        validate_binding(binding); source = self._payload(binding["storage_id"], snapshot); meta = self._meta(binding["storage_id"], snapshot)
        require(source.is_dir() and not source.is_symlink() and meta.is_file() and not meta.is_symlink(), "snapshot missing")
        manifest = json.loads(meta.read_text())
        require(isinstance(manifest, dict) and manifest.get("schema") == 2 and
                manifest.get("binding") == binding and manifest.get("snapshot") == snapshot,
                "restore metadata/binding/snapshot mismatch")
        rows = manifest.get("files")
        total = manifest.get("total_bytes")
        require(isinstance(rows, list) and type(total) is int and total >= 0,
                "backup manifest missing files/total_bytes")
        seen = set(); computed_total = 0
        for row in rows:
            require(isinstance(row, dict), "backup manifest row invalid")
            rel = safe_path(row.get("path"))
            require(rel not in seen, "duplicate path in backup manifest: " + rel)
            seen.add(rel)
            require(type(row.get("size")) is int and row["size"] >= 0 and
                    isinstance(row.get("sha256"), str) and len(row["sha256"]) == 64 and
                    all(c in "0123456789abcdef" for c in row["sha256"]), "backup manifest row invalid")
            computed_total += row["size"]
        require(len(seen) == len(rows) and computed_total == total, "backup manifest count/total mismatch")
        # Compare the payload directory with the manifest before creating any visible target.
        payload_files = []
        def onerror(err):
            raise err
        for current, dirs, filenames in os.walk(source, followlinks=False, onerror=onerror):
            cp = pathlib.Path(current); rel = cp.relative_to(source)
            for d in dirs:
                require(not (cp / d).is_symlink(), "snapshot directory symlink refused")
            for name in filenames:
                p = cp / name
                require(not p.is_symlink() and p.is_file(), "snapshot special file refused")
                payload_files.append(str(rel / name) if str(rel) != "." else name)
        require(set(payload_files) == seen and len(payload_files) == len(seen),
                "snapshot payload differs from manifest (missing/extra/duplicate)")
        target = pathlib.Path(target)
        require(not target.exists() and not target.is_symlink(), "restore target already exists; refusing overwrite")
        parent = target.parent
        if not parent.exists() or parent.is_symlink():
            raise ExchangeError("restore parent missing or symlink")
        stage = pathlib.Path(tempfile.mkdtemp(prefix=".restore-", dir=parent))
        try:
            stage.rmdir(); stage.mkdir(mode=0o750)
            for row in rows:
                rel = safe_path(row.get("path"))
                src = source / rel; out = stage / rel
                require(src.parent.resolve() == (source / pathlib.Path(rel).parent).resolve() and
                        src.resolve().is_relative_to(source.resolve()), "cross-root path refused")
                require(not src.is_symlink() and src.is_file(), "snapshot file missing/symlink")
                out.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
                with open(src, "rb") as fin, open(out, "xb") as fout:
                    shutil.copyfileobj(fin, fout, 1024 * 1024); fout.flush(); os.fsync(fout.fileno())
                sha, size = digest_file(out)
                require(sha == row.get("sha256") and size == row.get("size"), "restore digest mismatch")
            os.rename(stage, target)
            return {"target": str(target), "files": len(rows), "verified": True}
        except BaseException:
            shutil.rmtree(stage, ignore_errors=True); raise
    def delete(self, binding, snapshot):
        validate_binding(binding); target = self._payload(binding["storage_id"], snapshot); meta = self._meta(binding["storage_id"], snapshot)
        require(target.is_dir() and not target.is_symlink(), "snapshot missing")
        manifest = json.loads(meta.read_text())
        require(manifest.get("binding") == binding, "backup belongs to another user")
        shutil.rmtree(target)
        meta.unlink(missing_ok=True)

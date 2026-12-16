"""Authorized-version bulk export interface. Only IDs/versions from the explicit list are read."""
from __future__ import annotations
import hashlib
import json
import os
import pathlib
import shutil
try:
    from .archive import ArchiveError, ArchiveStore, atomic_write, directory_fsync, parse_json, require, sha256_file, validate_manifest
except ImportError:
    from archive import ArchiveError, ArchiveStore, atomic_write, directory_fsync, parse_json, require, sha256_file, validate_manifest


def export_versions(archive_root, versions, output_root):
    archive = ArchiveStore("", archive_root)
    if not isinstance(versions, list) or not versions:
        raise ArchiveError("version list must be a non-empty array")
    seen = set()
    selected = []
    for item in versions:
        if not isinstance(item, dict) or not isinstance(item.get("paperId"), str) or type(item.get("version")) is not int:
            raise ArchiveError("each export entry needs paperId and integer version")
        key = (item["paperId"], item["version"])
        require(key not in seen, "duplicate export entry")
        seen.add(key)
        manifest = archive.manifest_path(item["paperId"], item["version"])
        require(manifest.is_file() and not manifest.is_symlink(), "requested version is not archived")
        raw = manifest.read_bytes()
        info, _ = parse_json(raw, "manifest"), None
        # validate through the archive's own verifier before any output
        require(archive.receipt_path(item["paperId"], item["version"]).is_file(), "requested version has no receipt")
        selected.append((item["paperId"], item["version"], raw, info))
    # Verify all requested versions first; no output on any failure.
    for paper_id, version, raw, info in selected:
        parsed, _ = validate_manifest(raw, paper_id, version, archive.now)
        archive._verify_batch(archive.batch_path(parsed), parsed)
        receipt = archive._existing_receipt(paper_id, version)
        require(receipt and receipt.get("manifestSha256") == hashlib.sha256(raw).hexdigest() and
                receipt.get("status") == "archived", "version verification failed")
    output = pathlib.Path(output_root)
    if output.exists():
        raise ArchiveError("export output already exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = pathlib.Path(os.path.join(str(output.parent), ".export-" + os.urandom(8).hex()))
    stage.mkdir(mode=0o750)
    try:
        rows = []
        for paper_id, version, raw, info in selected:
            root = stage / paper_id / ("v%d" % version)
            root.mkdir(parents=True, mode=0o750)
            batch = archive.batch_path(info)
            for entry in info["files"]:
                source = batch / entry["path"]
                target = root / entry["path"]
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
                with open(source, "rb") as src, open(target, "xb") as dst:
                    digest = hashlib.sha256(); size = 0
                    while True:
                        block = src.read(1024 * 1024)
                        if not block: break
                        size += len(block); digest.update(block); dst.write(block)
                    dst.flush(); os.fsync(dst.fileno())
                require(size == entry["size"] and digest.hexdigest() == entry["sha256"], "export digest mismatch")
                rows.append({"paperId": paper_id, "version": version, "path": entry["path"],
                             "size": size, "sha256": digest.hexdigest()})
            (root / "manifest.json").write_bytes(raw)
            (root / "_归档说明.txt").write_bytes((batch / "_归档说明.txt").read_bytes())
        atomic_write(stage / "export-manifest.json", (json.dumps({"schema": 2, "versions": [
            {"paperId": p, "version": v, "manifestSha256": hashlib.sha256(r).hexdigest()} for p, v, r, i in selected],
            "files": rows}, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode(), 0o440)
        os.rename(stage, output)
        directory_fsync(output.parent)
        return {"output": str(output), "versions": len(selected), "files": len(rows),
                "bytes": sum(row["size"] for row in rows)}
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise

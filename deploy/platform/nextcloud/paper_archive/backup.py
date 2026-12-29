"""Independent backup adapter and restore drill for the R46 paper archive.

The adapter deliberately refuses to call a copy "backup verified" unless the target exists,
the archive and backup failure domains are explicitly different, and the actual storage device
is also different. A simulated two-root drill is reported as `simulated`, never as production
off-site verification. Encryption is provided by the deployment target/key reference; the
adapter never reads or stores key material and records only the opaque key reference.
"""
from __future__ import annotations
import hashlib
import json
import os
import pathlib
import re
import shutil
import tempfile
from datetime import datetime, timezone
try:
    from .archive import ArchiveError, ArchiveStore, atomic_write, directory_fsync, parse_json, require, sha256_file
except ImportError:
    from archive import ArchiveError, ArchiveStore, atomic_write, directory_fsync, parse_json, require, sha256_file


class BackupAdapter:
    def __init__(self, archive_root, backup_root, archive_domain="", backup_domain="",
                 simulated=False, key_reference="", retain=7):
        self.archive_root = pathlib.Path(archive_root)
        self.backup_root = pathlib.Path(backup_root)
        self.archive_domain = archive_domain
        self.backup_domain = backup_domain
        self.simulated = simulated
        self.key_reference = key_reference
        self.retain = int(retain)
        if self.retain < 1:
            raise ValueError("retain must be >= 1")

    def _state_path(self):
        return self.backup_root / "state.json"

    def _state(self):
        path = self._state_path()
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text())
        except Exception:
            return {}

    def _save_state(self, state):
        if not self.backup_root.is_dir() or self.backup_root.is_symlink():
            return
        atomic_write(self._state_path(), (json.dumps(state, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode(), 0o600)

    def _domain_status(self):
        if not self.archive_root.is_dir() or self.archive_root.is_symlink():
            return "unverified", "archive root missing"
        if not self.backup_root.exists() or self.backup_root.is_symlink() or not self.backup_root.is_dir():
            return "unverified", "backup target missing"
        if not self.archive_domain or not self.backup_domain or self.archive_domain == self.backup_domain:
            return "unverified", "failure domains not proven distinct"
        try:
            same_device = os.stat(self.archive_root).st_dev == os.stat(self.backup_root).st_dev
        except OSError:
            return "unverified", "storage device cannot be inspected"
        if same_device and not self.simulated:
            return "unverified", "same storage device is not an independent failure domain"
        if self.simulated:
            return "simulated", "explicit two-root simulation; not off-site evidence"
        if self.key_reference:
            key = pathlib.Path(self.key_reference)
            if not key.is_file() or key.is_symlink():
                return "unverified", "key reference is not a regular readable reference"
        return "verified-local", "different explicit domains and storage devices"

    def _collect(self, root):
        rows = []
        for current, dirnames, filenames in os.walk(root, followlinks=False):
            current_path = pathlib.Path(current)
            require(not any((current_path / name).is_symlink() for name in dirnames),
                    "unsupported directory link in backup source")
            for name in dirnames:
                rel = str((current_path / name).relative_to(root))
                rows.append({"path": rel, "type": "dir"})
            for name in filenames:
                path = current_path / name
                if path.is_symlink() or not path.is_file():
                    raise ArchiveError("unsupported symlink or special file in backup source")
                digest, size = sha256_file(path)
                rows.append({"path": str(path.relative_to(root)), "type": "file", "size": size,
                             "sha256": digest, "mode": oct(path.stat().st_mode & 0o777)})
        return rows

    def _copy_verified(self, source_root, target_root, skip_top=()):
        target_root.mkdir(mode=0o750, parents=True)
        for current, dirnames, filenames in os.walk(source_root, followlinks=False):
            current_path = pathlib.Path(current)
            rel_dir = current_path.relative_to(source_root)
            if rel_dir == pathlib.Path(".") and skip_top:
                dirnames[:] = [name for name in dirnames if name not in skip_top]
            require(not any((current_path / name).is_symlink() for name in dirnames),
                    "unsupported directory link in backup source")
            destination = target_root / rel_dir
            destination.mkdir(parents=True, exist_ok=True, mode=0o750)
            for name in filenames:
                if rel_dir == pathlib.Path(".") and name in skip_top:
                    continue
                source = current_path / name
                target = destination / name
                if source.is_symlink() or not source.is_file():
                    raise ArchiveError("unsupported file in backup source")
                digest, size = sha256_file(source)
                with open(source, "rb") as src, open(target, "xb") as dst:
                    while True:
                        block = src.read(1024 * 1024)
                        if not block:
                            break
                        dst.write(block)
                    dst.flush()
                    os.fsync(dst.fileno())
                check, check_size = sha256_file(target)
                require(check == digest and check_size == size, "backup copy digest mismatch")
                os.chmod(target, source.stat().st_mode & 0o444)
        return target_root

    def backup(self):
        archive = ArchiveStore("", self.archive_root)
        archive_report = archive.verify_archive()
        status, reason = self._domain_status()
        state = self._state()
        state.update({"archiveStatus": "verified" if archive_report["ok"] else "failed",
                      "archiveProblems": archive_report["problems"][:20],
                      "backupStatus": status, "backupReason": reason,
                      "keyReference": self.key_reference or None,
                      "checkedAt": datetime.now(timezone.utc).isoformat()})
        if status == "unverified":
            self._save_state(state)
            return state
        if not archive_report["ok"]:
            state["backupStatus"] = "unverified"
            state["backupReason"] = "archive verification failed"
            self._save_state(state)
            return state
        # Build and verify a complete snapshot before calling the backup successful.
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        snapshots = self.backup_root / "snapshots"
        snapshots.mkdir(mode=0o750, exist_ok=True)
        target = snapshots / stamp
        if target.exists():
            raise ArchiveError("backup snapshot already exists")
        stage = pathlib.Path(tempfile.mkdtemp(prefix=".backup-", dir=self.backup_root))
        try:
            stage.rmdir()
            self._copy_verified(self.archive_root, stage, skip_top=("staging", "locked", ".lock"))
            rows = self._collect(stage)
            manifest = {"schema": 2, "snapshot": stamp, "archiveDomain": self.archive_domain,
                        "backupDomain": self.backup_domain, "simulated": self.simulated,
                        "keyReference": self.key_reference or None, "files": rows}
            atomic_write(stage / "backup-manifest.json", (json.dumps(manifest, ensure_ascii=False,
                                                                      sort_keys=True, indent=1) + "\n").encode(), 0o440)
            os.rename(stage, target)
            directory_fsync(snapshots)
            # read back every backed-up file from the final snapshot
            for row in rows:
                path = target / row["path"]
                if row["type"] == "file":
                    digest, size = sha256_file(path)
                    require(digest == row["sha256"] and size == row["size"], "backup snapshot readback failed")
            state.update({"backupStatus": status, "lastSnapshot": stamp,
                          "snapshotFiles": sum(1 for row in rows if row["type"] == "file"),
                          "snapshotBytes": sum(row.get("size", 0) for row in rows)})
            self._save_state(state)
            self._rotate(snapshots, stamp)
            return state
        except BaseException:
            if stage.exists():
                shutil.rmtree(stage, ignore_errors=True)
            state.update({"backupStatus": "unverified", "backupReason": "backup copy/verification failed"})
            self._save_state(state)
            raise

    def _rotate(self, snapshots, current):
        complete = []
        for folder in sorted(snapshots.iterdir(), reverse=True):
            if folder.name == current or folder.is_symlink() or not folder.is_dir():
                continue
            manifest = folder / "backup-manifest.json"
            if not manifest.is_file():
                continue
            try:
                data = json.loads(manifest.read_text())
                if data.get("schema") == 2 and data.get("snapshot") == folder.name:
                    complete.append(folder)
            except Exception:
                continue
        for folder in complete[self.retain - 1:]:
            shutil.rmtree(folder, ignore_errors=True)

    def restore(self, snapshot, target_root):
        snapshot = pathlib.Path(snapshot)
        target = pathlib.Path(target_root)
        require(snapshot.is_dir() and not snapshot.is_symlink(), "backup snapshot missing")
        if os.path.lexists(target):
            raise ArchiveError("restore target must not exist")
        manifest = snapshot / "backup-manifest.json"
        require(manifest.is_file() and not manifest.is_symlink(), "backup manifest missing")
        data = json.loads(manifest.read_text())
        require(data.get("schema") == 2, "backup manifest schema")
        rows = data.get("files")
        require(isinstance(rows, list) and rows and all(
            isinstance(row, dict) and isinstance(row.get("path"), str) for row in rows
        ), "backup inventory missing")
        parent = target.parent
        if not parent.exists():
            raise ArchiveError("restore target parent must exist")
        stage = pathlib.Path(tempfile.mkdtemp(prefix=".restore-", dir=parent))
        try:
            stage.rmdir()
            self._copy_verified(snapshot, stage, skip_top=("backup-manifest.json",))
            # Enumerate the staged copy independently. Missing, extra or
            # duplicated records must all fail before the target appears.
            actual = self._collect(stage)
            require(sorted(actual, key=lambda x: x["path"]) == sorted(rows, key=lambda x: x["path"]),
                    "restored inventory or file mismatch")
            archive = ArchiveStore("", stage)
            report = archive.verify_archive()
            require(report["ok"], "restored archive verification failed")
            os.rename(stage, target)
            return {"target": str(target), "verified": True, "files": sum(1 for r in actual if r["type"] == "file")}
        except BaseException:
            shutil.rmtree(stage, ignore_errors=True)
            raise

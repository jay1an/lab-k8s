import hashlib, json, os, pathlib, shutil, stat, sys, tempfile, threading, unittest
from unittest import mock
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from paper_archive import archive, backup, export

NOW = "2020-01-01T00:00:00+00:00"

def person(uid):
    return {"uid": uid, "name": uid, "login": uid + "@example.invalid"}

def make_case(papers, version=1, number="LAB-2026-0001", year=2026, advisor="advisor-a", files=None, extra=None):
    root = pathlib.Path(tempfile.mkdtemp(prefix="r46-paper-"))
    queue = root / "queue"; store = root / "archive"
    item = {"schema": 2, "paperId": papers, "version": version, "number": number,
            "archiveYear": year, "owner": person("student-a"), "advisor": person(advisor),
            "approvedBy": person("advisor-b"), "approvedAt": NOW,
            "metadata": {"title": "示例论文", "publicationStatus": "submitted"},
            "files": []}
    qdir = queue / papers / ("v%d" % version); fdir = qdir / "files"; fdir.mkdir(parents=True)
    entries = files if files is not None else {"01-论文材料/说明.txt": b"paper"}
    for relative, data in entries.items():
        target = fdir / relative; target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(data)
        item["files"].append({"path": relative, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    if extra:
        for relative in extra.get("empty_dirs", []): (fdir / relative).mkdir(parents=True, exist_ok=True)
        item.update(extra.get("manifest", {}))
    raw = (json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n").encode()
    (qdir / "manifest.json").write_bytes(raw)
    (qdir / "READY").write_bytes((hashlib.sha256(raw).hexdigest() + "\n").encode())
    return root, queue, store, qdir, item

def chmod_tree(path):
    for current, dirs, files in os.walk(path):
        for name in dirs:
            os.chmod(pathlib.Path(current) / name, 0o750)
        os.chmod(current, 0o750)
        for name in files:
            path = pathlib.Path(current) / name
            if not path.is_symlink():
                os.chmod(path, 0o640)

class Tests(unittest.TestCase):
    def tearDown(self):
        for root in getattr(self, "_roots", []):
            if root.exists():
                chmod_tree(root); shutil.rmtree(root, ignore_errors=True)
    def made(self, *args, **kw):
        value = make_case(*args, **kw); self._roots = getattr(self, "_roots", []) + [value[0]]
        return value
    def test_nested_chinese_empty_dirs_same_filename_two_papers_dual_versions(self):
        root, queue, store, qdir, info = self.made("a" * 32, files={"01-论文材料/附录/表格.txt": b"one", "02-原始数据/数据.csv": b"csv"}, extra={"empty_dirs": ["01-论文材料/空目录"]})
        root2, queue2, store2, qdir2, _ = self.made("b" * 32, number="LAB-2026-0002", files={"01-论文材料/附录/表格.txt": b"two"})
        self._roots += [root2]
        archive.ArchiveStore(queue, store).process_queue()
        archive.ArchiveStore(queue2, store).process_queue()
        batch1 = store / "by-year/2026/advisor-a" / ("a" * 32) / "v1"
        batch2 = store / "by-year/2026/advisor-a" / ("b" * 32) / "v1"
        self.assertEqual((batch1 / "01-论文材料/附录/表格.txt").read_bytes(), b"one")
        self.assertEqual((batch2 / "01-论文材料/附录/表格.txt").read_bytes(), b"two")
        self.assertTrue((batch1 / "01-论文材料/空目录").is_dir())
        self.assertTrue((batch1 / "_归档说明.txt").is_file() and (batch1 / "_归档元数据.json").is_file())
        # same paper version 2 after advisor reassignment; number/year stay first
        root3, queue3, _, _, _ = self.made("a" * 32, version=2, advisor="advisor-new", number="LAB-2026-0001", files={"01-论文材料/说明.txt": b"v2"})
        self._roots += [root3]
        archive.ArchiveStore(queue3, store).process_queue()
        self.assertTrue((store / "by-year/2026/advisor-new" / ("a" * 32) / "v2").is_dir())
        self.assertTrue((store / "by-year/2026/advisor-a" / ("a" * 32) / "v1").is_dir())
        self.assertTrue(archive.ArchiveStore("", store).verify_archive()["ok"])
        # duplicate version with different content refused, old bytes/receipt kept
        qv = qdir / "files/01-论文材料/说明.txt"; qv.write_bytes(b"changed")
        raw = json.loads((qdir / "manifest.json").read_text()); raw["files"][0]["size"] = len(b"changed"); raw["files"][0]["sha256"] = hashlib.sha256(b"changed").hexdigest()
        rawb = (json.dumps(raw, ensure_ascii=False, sort_keys=True) + "\n").encode(); (qdir / "manifest.json").write_bytes(rawb); (qdir / "READY").write_bytes((hashlib.sha256(rawb).hexdigest() + "\n").encode())
        result = archive.ArchiveStore(queue, store).process_queue()
        self.assertEqual(result["failed"], 1)
        self.assertEqual((batch1 / "01-论文材料/附录/表格.txt").read_bytes(), b"one")
    def test_corrupt_inputs_paths_symlinks_and_number_collision_rejected(self):
        root, queue, store, qdir, info = self.made("c" * 32, files={"a.txt": b"a"})
        # corrupt file after manifest
        (qdir / "files/a.txt").write_bytes(b"corrupt")
        self.assertEqual(archive.ArchiveStore(queue, store).process_queue()["failed"], 1)
        self.assertFalse((store / "receipts" / ("c" * 32)).exists())
        # symlink and special files rejected
        root2, queue2, store2, qdir2, _ = self.made("d" * 32, files={"a.txt": b"a"})
        self._roots += [root2]
        os.unlink(qdir2 / "files/a.txt"); os.symlink("/etc/hostname", qdir2 / "files/a.txt")
        self.assertEqual(archive.ArchiveStore(queue2, store2).process_queue()["failed"], 1)
        # duplicate number from a different paper
        root3, queue3, _, _, _ = self.made("e" * 32, files={"a.txt": b"a"})
        self._roots += [root3]
        self.assertEqual(archive.ArchiveStore(queue3, store2).process_queue()["archived"], 1)
        root5, queue5, _, _, _ = self.made("a" * 32, number="LAB-2026-0001", files={"a.txt": b"a"})
        self._roots += [root5]
        self.assertEqual(archive.ArchiveStore(queue5, store2).process_queue()["failed"], 1)
        # manifest path traversal is rejected before file access
        root4, queue4, store4, qdir4, info4 = self.made("f" * 32, files={"ok.txt": b"x"})
        self._roots += [root4]
        m = json.loads((qdir4 / "manifest.json").read_text()); m["files"] = [{"path": "../escape", "size": 1, "sha256": "0" * 64}]
        raw = (json.dumps(m, ensure_ascii=False, sort_keys=True) + "\n").encode(); (qdir4 / "manifest.json").write_bytes(raw); (qdir4 / "READY").write_bytes((hashlib.sha256(raw).hexdigest() + "\n").encode())
        self.assertEqual(archive.ArchiveStore(queue4, store4).process_queue()["failed"], 1)
    def test_interrupted_publish_and_receipt_rebuild(self):
        root, queue, store, qdir, info = self.made("1" * 32)
        original = archive.os.rename
        def fail(a, b):
            if str(b).endswith("/v1"): raise OSError("simulated power loss")
            return original(a, b)
        with mock.patch.object(archive.os, "rename", fail):
            self.assertEqual(archive.ArchiveStore(queue, store).process_queue()["failed"], 1)
        self.assertFalse((store / "receipts" / ("1" * 32) / "v1.json").exists())
        archive.ArchiveStore(queue, store).process_queue()
        receipt = store / "receipts" / ("1" * 32) / "v1.json"
        self.assertTrue(receipt.is_file())
        self.assertEqual(stat.S_IMODE(receipt.stat().st_mode), 0o440)
        receipt.unlink(); (store / "events" / ("1" * 32) / "v1.json").unlink()
        result = archive.ArchiveStore("", store).rebuild_receipts()
        self.assertTrue(result["ok"]); self.assertTrue(receipt.is_file())
        self.assertTrue(archive.ArchiveStore("", store).verify_archive()["ok"])
    def test_concurrent_publish_is_idempotent_and_lock_serializes(self):
        root, queue, store, qdir, info = self.made("2" * 32)
        results = []
        def run(): results.append(archive.ArchiveStore(queue, store).process_queue())
        threads = [threading.Thread(target=run) for _ in range(2)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(len(results), 2)
        self.assertEqual(sum(r["archived"] for r in results), 1)
        self.assertEqual(sum(r["idempotent"] for r in results), 1)
        self.assertTrue((store / "receipts" / ("2" * 32) / "v1.json").is_file())
    def test_no_reissue_after_raw_bytes_change_or_an_unexpected_file(self):
        root, queue, store, _, info = self.made("7" * 32)
        receiver = archive.ArchiveStore(queue, store)
        self.assertEqual(receiver.process_queue()["archived"], 1)
        folder = receiver.batch_path(info)
        manifest = folder / "manifest.json"
        raw = manifest.read_bytes()
        receipt = receiver.receipt_path(info["paperId"], 1)
        before = receipt.read_bytes()
        chmod_tree(folder)
        manifest.write_bytes(raw + b"\n")
        self.assertEqual(json.loads(raw), json.loads(manifest.read_bytes()))
        self.assertEqual(receiver.process_queue()["failed"], 1)
        self.assertFalse(receiver.verify_archive()["ok"])
        self.assertEqual(receipt.read_bytes(), before)
        with self.assertRaises(archive.ArchiveError):
            export.export_versions(store, [{"paperId": info["paperId"], "version": 1}], root / "out")
        manifest.write_bytes(raw)
        extra = folder / "unexpected"
        extra.write_bytes(b"unexpected")
        self.assertEqual(receiver.process_queue()["failed"], 1)
        selection = [{"paperId": info["paperId"], "version": 1}]
        with self.assertRaises(archive.ArchiveError):
            export.export_versions(store, selection, root / "out")
        self.assertFalse((root / "out").exists())
        extra.unlink()
        self.assertEqual(receiver.process_queue()["idempotent"], 1)
        self.assertEqual(receipt.read_bytes(), before)
        self.assertEqual(export.export_versions(store, selection, root / "out")["versions"], 1)

    def test_restored_inventory_must_be_complete_and_exact(self):
        root, queue, store, _, _ = self.made("8" * 32)
        self.assertEqual(archive.ArchiveStore(queue, store).process_queue()["archived"], 1)
        target = root / "backup"
        target.mkdir()
        adapter = backup.BackupAdapter(store, target, "site-a", "site-b", simulated=True)
        snapshot = target / "snapshots" / adapter.backup()["lastSnapshot"]
        manifest = snapshot / "backup-manifest.json"
        data = json.loads(manifest.read_bytes())
        manifest.chmod(0o600)
        rows = data["files"]
        for wrong in ([], rows[1:], rows + rows[:1], rows + [{"type": "file", "path": "missing"}]):
            manifest.write_text(json.dumps(dict(data, files=wrong)))
            with self.assertRaises(archive.ArchiveError):
                adapter.restore(snapshot, root / "restored")
            self.assertFalse((root / "restored").exists())
            self.assertFalse(list(root.glob(".restore-*")))

    def test_backup_independence_missing_same_domain_and_restore(self):
        root, queue, store, qdir, info = self.made("3" * 32, files={"01-论文材料/大文件.bin": b"x" * (8 * 1024 * 1024)})
        archive.ArchiveStore(queue, store).process_queue()
        missing = root / "missing-backup"
        state = backup.BackupAdapter(store, missing, "site-a", "site-b", simulated=True).backup()
        self.assertEqual(state["backupStatus"], "unverified"); self.assertFalse(missing.exists())
        same = root / "same-domain"; same.mkdir()
        state = backup.BackupAdapter(store, same, "site-a", "site-a", simulated=False).backup()
        self.assertEqual(state["backupStatus"], "unverified")
        target = root / "backup"; target.mkdir()
        adapter = backup.BackupAdapter(store, target, "site-a", "site-b", simulated=True)
        state = adapter.backup()
        self.assertEqual(state["backupStatus"], "simulated")
        restored = root / "restored"
        adapter.restore(target / "snapshots" / state["lastSnapshot"], restored)
        a = store / "by-year/2026/advisor-a" / ("3" * 32) / "v1/01-论文材料/大文件.bin"
        b = restored / "by-year/2026/advisor-a" / ("3" * 32) / "v1/01-论文材料/大文件.bin"
        self.assertEqual(b.read_bytes(), a.read_bytes())
        self.assertTrue(archive.ArchiveStore("", restored).verify_archive()["ok"])
    def test_authorized_export_and_reject_unarchived(self):
        root, queue, store, qdir, info = self.made("4" * 32, files={"01-论文材料/a.txt": b"export"})
        archive.ArchiveStore(queue, store).process_queue()
        out = root / "export"
        result = export.export_versions(store, [{"paperId": "4" * 32, "version": 1}], out)
        self.assertEqual(result["files"], 1)
        self.assertEqual((out / ("4" * 32) / "v1/01-论文材料/a.txt").read_bytes(), b"export")
        self.assertTrue((out / "export-manifest.json").is_file())
        with self.assertRaises(Exception):
            export.export_versions(store, [{"paperId": "f" * 32, "version": 1}], root / "other")

    def test_case_and_unicode_normalization_collisions_rejected(self):
        # Two manifest paths that collide under casefold are refused before archival.
        root, queue, store, qdir, info = self.made("5" * 32, files={"Dir/Report.txt": b"a"})
        self._roots.append(root)
        m = json.loads((qdir / "manifest.json").read_text())
        (qdir / "files" / "dir").mkdir(); (qdir / "files" / "dir" / "report.txt").write_bytes(b"b")
        m["files"].append({"path": "dir/report.txt", "size": 1, "sha256": hashlib.sha256(b"b").hexdigest()})
        raw = (json.dumps(m, ensure_ascii=False, sort_keys=True) + "\n").encode()
        (qdir / "manifest.json").write_bytes(raw); (qdir / "READY").write_bytes((hashlib.sha256(raw).hexdigest() + "\n").encode())
        self.assertEqual(archive.ArchiveStore(queue, store).process_queue()["failed"], 1)
        # NFD is not accepted as an NFC component.
        root2, queue2, store2, qdir2, info2 = self.made("6" * 32, files={"cafe\u0301.txt": b"nfd"})
        self._roots.append(root2)
        self.assertEqual(archive.ArchiveStore(queue2, store2).process_queue()["failed"], 1)


    def test_audit_detects_tampered_and_missing_derived_records_then_rebuild(self):
        root, queue, store, qdir, info = self.made("7" * 32, files={"01-论文材料/说明.txt": b"audit"})
        self._roots.append(root)
        self.assertEqual(archive.ArchiveStore("", store).verify_archive(), {"checked": 0, "problems": [], "ok": True})
        archive.ArchiveStore(queue, store).process_queue()
        receipt_path = store / "receipts" / ("7" * 32) / "v1.json"
        original = json.loads(receipt_path.read_text())
        self.assertTrue(archive.ArchiveStore("", store).verify_archive()["ok"])
        # Tampered totalBytes must fail, and backup must not treat it as verified.
        tampered = dict(original); tampered["totalBytes"] += 1
        receipt_path.chmod(0o640)
        receipt_path.write_text(json.dumps(tampered, ensure_ascii=False))
        report = archive.ArchiveStore("", store).verify_archive()
        self.assertFalse(report["ok"]); self.assertEqual(report["checked"], 1)
        backup_root = root / "backup"; backup_root.mkdir()
        backup_state = backup.BackupAdapter(store, backup_root, "site-a", "site-b", simulated=True).backup()
        self.assertEqual(backup_state["backupStatus"], "unverified")
        rebuilt = archive.ArchiveStore("", store).rebuild_receipts()
        self.assertTrue(rebuilt["ok"])
        repaired = json.loads(receipt_path.read_text())
        self.assertEqual(repaired["archivedAt"], original["archivedAt"])
        self.assertTrue(archive.ArchiveStore("", store).verify_archive()["ok"])
        # Missing protected manifest/event must also fail, then rebuild from verified batch.
        (store / "manifests" / ("7" * 32) / "v1.json").unlink()
        self.assertFalse(archive.ArchiveStore("", store).verify_archive()["ok"])
        self.assertTrue(archive.ArchiveStore("", store).rebuild_receipts()["ok"])
        self.assertTrue(archive.ArchiveStore("", store).verify_archive()["ok"])
        (store / "events" / ("7" * 32) / "v1.json").unlink()
        self.assertFalse(archive.ArchiveStore("", store).verify_archive()["ok"])
        self.assertTrue(archive.ArchiveStore("", store).rebuild_receipts()["ok"])
        self.assertTrue(archive.ArchiveStore("", store).verify_archive()["ok"])
        # A corrupted batch cannot be repaired by receipt rebuild and must remain a failure.
        batch_file = store / "by-year/2026/advisor-a" / ("7" * 32) / "v1/01-论文材料/说明.txt"
        batch_file.chmod(0o640); batch_file.write_bytes(b"corrupt")
        self.assertFalse(archive.ArchiveStore("", store).verify_archive()["ok"])
        self.assertFalse(archive.ArchiveStore("", store).rebuild_receipts()["ok"])
        self.assertTrue(receipt_path.is_file())
        # Failure record is explicit/read-only, and a successful retry clears it.
        root2, queue2, store2, qdir2, _ = self.made("8" * 32, files={"a.txt": b"bad"})
        self._roots.append(root2)
        (qdir2 / "files/a.txt").write_bytes(b"tampered")
        result = archive.ArchiveStore(queue2, store2).process_queue()
        self.assertEqual(result["failed"], 1)
        failure = json.loads((store2 / "failures" / ("8" * 32) / "v1.json").read_text())
        self.assertEqual(failure["status"], "failed"); self.assertTrue(failure["retryable"])
        self.assertIn("message", failure); self.assertIn("attempts", failure)
        self.assertEqual(stat.S_IMODE((store2 / "failures" / ("8" * 32) / "v1.json").stat().st_mode), 0o440)


    def test_failure_context_sha_attempts_recovery_and_invalid_manifest(self):
        root, queue, store, qdir, info = self.made("9" * 32, files={"01-论文材料/说明.txt": b"good"})
        self._roots.append(root)
        good = (qdir / "files/01-论文材料/说明.txt").read_bytes()
        (qdir / "files/01-论文材料/说明.txt").write_bytes(b"tampered")
        result = archive.ArchiveStore(queue, store).process_queue()
        self.assertEqual(result["failed"], 1)
        failure_path = store / "failures" / ("9" * 32) / "v1.json"
        failure = json.loads(failure_path.read_text())
        manifest_sha = hashlib.sha256((qdir / "manifest.json").read_bytes()).hexdigest()
        self.assertEqual(failure["manifestSha256"], manifest_sha)
        self.assertEqual(failure["number"], "LAB-2026-0001")
        self.assertEqual(failure["version"], 1)
        self.assertEqual(failure["attempts"], 1)
        self.assertFalse((store / "receipts" / ("9" * 32) / "v1.json").exists())
        archive.ArchiveStore(queue, store).process_queue()
        self.assertEqual(json.loads(failure_path.read_text())["attempts"], 2)
        (qdir / "files/01-论文材料/说明.txt").write_bytes(good)
        result = archive.ArchiveStore(queue, store).process_queue()
        self.assertEqual(result["archived"], 1)
        self.assertFalse(failure_path.exists())
        self.assertTrue((store / "receipts" / ("9" * 32) / "v1.json").is_file())
        # Verified READY identifies the bytes, never an unvalidated archive number.
        root2, queue2, store2, qdir2, _ = self.made("a" * 32, files={"a.txt": b"bad"})
        self._roots.append(root2)
        m = json.loads((qdir2 / "manifest.json").read_text()); m.pop("owner")
        raw = (json.dumps(m, ensure_ascii=False, sort_keys=True) + "\n").encode()
        (qdir2 / "manifest.json").write_bytes(raw); (qdir2 / "READY").write_bytes((hashlib.sha256(raw).hexdigest() + "\n").encode())
        archive.ArchiveStore(queue2, store2).process_queue()
        bad_failure = json.loads((store2 / "failures" / ("a" * 32) / "v1.json").read_text())
        self.assertEqual(bad_failure["manifestSha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(bad_failure["code"], "invalid_manifest")
        self.assertIsNone(bad_failure["number"])
        (qdir2 / "READY").write_bytes(b"0" * 64 + b"\n")
        archive.ArchiveStore(queue2, store2).process_queue()
        mismatch = json.loads((store2 / "failures" / ("a" * 32) / "v1.json").read_text())
        self.assertIsNone(mismatch["manifestSha256"])
        # A failure on version 2 must not be recorded against version 1.
        root3, queue3, _, _, _ = self.made("9" * 32, version=2, number="LAB-2026-0001", files={"01-论文材料/说明.txt": b"v2"})
        self._roots.append(root3)
        (root3 / "queue" / ("9" * 32) / "v2" / "files/01-论文材料/说明.txt").write_bytes(b"v2-tampered")
        archive.ArchiveStore(root3 / "queue", store).process_queue()
        f2 = json.loads((store / "failures" / ("9" * 32) / "v2.json").read_text())
        self.assertEqual(f2["version"], 2)
        self.assertEqual(f2["manifestSha256"], hashlib.sha256((root3 / "queue" / ("9" * 32) / "v2" / "manifest.json").read_bytes()).hexdigest())
        self.assertFalse((store / "failures" / ("9" * 32) / "v1.json").exists())
        self.assertTrue((store / "receipts" / ("9" * 32) / "v1.json").is_file())

if __name__ == '__main__':
    unittest.main()

import hashlib
import json
import importlib.util
import errno
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
spec = importlib.util.spec_from_file_location("accept_nfs", BASE / "accept-nfs.py")
accept = importlib.util.module_from_spec(spec)
spec.loader.exec_module(accept)


class AcceptanceTests(unittest.TestCase):
    def test_only_edquot_proves_quota_and_only_owned_fill_file_is_removed(self):
        for error, succeeds in ((errno.EDQUOT, True), (errno.ENOSPC, False), (errno.EIO, False)):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                marker = root / "checkpoint"; marker.write_bytes(b"keep")
                with patch.object(accept.os, "write", side_effect=OSError(error, "fixture")):
                    if succeeds:
                        self.assertEqual(accept.bounded_fill(root / "fill", 1024), 0)
                    else:
                        with self.assertRaises(RuntimeError): accept.bounded_fill(root / "fill", 1024)
                self.assertFalse((root / "fill").exists())
                self.assertEqual(marker.read_bytes(), b"keep")
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(RuntimeError): accept.bounded_fill(Path(temporary) / "fill", 1024)
            self.assertFalse((Path(temporary) / "fill").exists())

    def test_existing_or_symlink_probe_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); target = root / "target"; target.write_bytes(b"private")
            link = root / "probe"; link.symlink_to(target)
            with self.assertRaises(FileExistsError): accept.exclusive(link, b"bad")
            with self.assertRaises(OSError): accept.read_marker(link)
            self.assertEqual(target.read_bytes(), b"private")

    def test_retention_and_cleanup_check_hash_and_refuse_unknown_contents(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); run = root / ".lab-storage-accept-fixture"; run.mkdir()
            (run / "checkpoint").write_bytes(b"persist")
            payload = {"home": str(root), "run": run.name, "sha256": hashlib.sha256(b"persist").hexdigest()}
            self.assertEqual(accept.worker("verify", json.dumps(payload)), {"retained": True})
            (run / "other-data").write_bytes(b"keep")
            with self.assertRaises(ValueError): accept.worker("cleanup", json.dumps(payload))
            self.assertTrue((run / "checkpoint").exists())
            (run / "other-data").unlink()
            wrong = {**payload, "sha256": "0" * 64}
            with self.assertRaises(RuntimeError): accept.worker("cleanup", json.dumps(wrong))
            accept.worker("cleanup", json.dumps(payload))
            self.assertFalse(run.exists())


if __name__ == "__main__":
    unittest.main()

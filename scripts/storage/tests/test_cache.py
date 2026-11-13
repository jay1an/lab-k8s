import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
spec = importlib.util.spec_from_file_location("cache", BASE / "cache.py")
cache = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cache)


class Args:
    def __init__(self, **values):
        self.root = values.pop("root")
        self.source = values.get("source")
        self.resource = values.get("resource", "qwen-7b")
        self.revision = values.get("revision", "rev-001")
        self.namespace = values.get("namespace", "u-abc")
        self.claim = values.get("claim", "cache")
        self.node = values.get("node", "lab-t4-01")
        self.action = values.get("action", "add")
        self.execute = values.get("execute", False)


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "cache"
        self.source = Path(self.temp.name) / "source"
        (self.source / "weights").mkdir(parents=True)
        (self.source / "config.json").write_text('{"model":"qwen"}')
        (self.source / "weights" / "part-0").write_bytes(b"weights-" * 100)

    def publish(self, execute=False, **overrides):
        values = {"root": str(self.root), "source": str(self.source), "execute": execute}
        values.update(overrides)
        return cache.publish(Args(**values))

    def test_plan_mode_changes_nothing(self):
        report = self.publish()
        self.assertEqual(report["mode"], "plan")
        self.assertEqual(report["files"], 2)
        self.assertFalse(self.root.exists())

    def test_publish_is_atomic_immutable_and_read_only(self):
        report = self.publish(execute=True)
        self.assertTrue(report["published"])
        target = cache.version_path(self.root, "qwen-7b", "rev-001")
        self.assertTrue((target / "manifest.json").is_file())
        self.assertEqual((target / "config.json").stat().st_mode & 0o777, 0o444)
        self.assertEqual((target / "weights").stat().st_mode & 0o777, 0o555)
        document = json.loads((self.root / "index.json").read_text())
        entry = document["resources"]["qwen-7b"]["revisions"]["rev-001"]
        self.assertEqual(entry["state"], "PUBLISHED")
        self.assertEqual(entry["files"], 2)
        with self.assertRaises(ValueError):
            self.publish(execute=True)

    def test_verify_detects_tampering(self):
        self.publish(execute=True)
        self.assertTrue(cache.verify(Args(root=str(self.root)))["ok"])
        victim = cache.version_path(self.root, "qwen-7b", "rev-001") / "config.json"
        os.chmod(victim, 0o644)
        victim.write_text("tampered")
        report = cache.verify(Args(root=str(self.root)))
        self.assertFalse(report["ok"])
        self.assertTrue(any("checksum" in problem for problem in report["revisions"][0]["problems"]))

    def test_retire_refuses_a_referenced_version(self):
        self.publish(execute=True)
        cache.reference(Args(root=str(self.root), action="add", execute=True))
        report = cache.retire(Args(root=str(self.root), execute=True))
        self.assertEqual(report["mode"], "refused")
        self.assertTrue(cache.version_path(self.root, "qwen-7b", "rev-001").exists())

    def test_retire_moves_unused_version_to_trash(self):
        self.publish(execute=True)
        with patch.object(cache, "in_use", return_value={"openFiles": 0, "scanComplete": True}):
            report = cache.retire(Args(root=str(self.root), execute=True))
        self.assertEqual(report["mode"], "execute")
        self.assertFalse(cache.version_path(self.root, "qwen-7b", "rev-001").exists())
        self.assertTrue(Path(report["movedTo"]).is_dir())

    def test_retire_refuses_an_incomplete_open_file_scan(self):
        self.publish(execute=True)
        with patch.object(cache, "in_use", return_value={"openFiles": 0, "scanComplete": False}):
            report = cache.retire(Args(root=str(self.root), execute=True))
        self.assertEqual(report["mode"], "refused")

    def test_render_is_read_only_and_node_pinned(self):
        self.publish(execute=True)
        rendered = cache.render(Args(root=str(self.root), namespace="u-abc", node="lab-t4-01"))
        pv, pvc = rendered["items"]
        self.assertEqual(pv["spec"]["accessModes"], ["ReadOnlyMany"])
        self.assertEqual(pv["spec"]["mountOptions"], ["ro"])
        self.assertEqual(pv["spec"]["local"]["path"], str(cache.version_path(self.root, "qwen-7b", "rev-001")))
        self.assertEqual(pv["spec"]["nodeAffinity"]["required"]["nodeSelectorTerms"][0]["matchExpressions"][0]["values"],
                         ["lab-t4-01"])
        self.assertEqual(pvc["spec"]["volumeName"], pv["metadata"]["name"])
        self.assertEqual(pvc["metadata"]["namespace"], "u-abc")
        self.assertEqual(pv["metadata"]["labels"]["lab.example/managed-by"], "lab-storage")
        self.assertEqual(pv["metadata"]["labels"]["lab.example/cache-revision"], "rev-001")

    def test_symlink_in_source_is_refused(self):
        (self.source / "link").symlink_to(self.source / "config.json")
        with self.assertRaises(ValueError):
            self.publish(execute=True)


if __name__ == "__main__":
    unittest.main()

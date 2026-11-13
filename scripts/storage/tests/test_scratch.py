import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
spec = importlib.util.spec_from_file_location("scratch", BASE / "scratch.py")
scratch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scratch)

sys.path.insert(0, str(BASE / "tests"))
from test_storage import FakeQuota  # noqa: E402

WORKSPACE = "585608ca-cffb-4ccd-a426-cec3c4d5dd6e"


class Args:
    def __init__(self, **values):
        self.root = values.pop("root")
        self.workspace = values.pop("workspace", WORKSPACE)
        self.size_mib = values.pop("size_mib", 200)
        self.uid = values.pop("uid", 10000)
        self.inode_limit = values.pop("inode_limit", 100000)
        self.node = values.pop("node", "lab-t4-01")
        self.namespace = values.pop("namespace", "u-" + WORKSPACE.replace("-", ""))
        self.storage = values
        self.execute = values.pop("execute", False)


class PreflightTests(unittest.TestCase):
    def mounts(self, data_options="rw,relatime,prjquota", root="/dev/sda2"):
        return {
            "/": {"source": root, "fstype": "ext4", "options": {"rw"}, "superOptions": {"rw"}},
            "/data": {"source": "/dev/sdb1", "fstype": "ext4", "options": set(data_options.split(",")),
                      "superOptions": set(data_options.split(","))},
        }

    def test_data_ssd_with_project_quota_is_ready(self):
        with patch.object(scratch, "read_mounts", return_value=self.mounts()), \
                patch.object(scratch.storage.LinuxQuota, "state",
                             return_value={"accounting": True, "enforcement": True}), \
                patch.object(scratch.os.path, "exists", return_value=True), \
                patch.object(scratch.os, "statvfs", return_value=os.statvfs(tempfile.gettempdir())), \
                patch.object(scratch.subprocess, "run", return_value=type("R", (), {"returncode": 0})()):
            report = scratch.preflight("/data", "/dev/sdb1", "/opt/lab-storage/bin/quota-helper")
        self.assertTrue(report["ready"], report["blockers"])
        self.assertEqual(report["checks"]["rootDevice"], "/dev/sda2")

    def test_system_disk_or_missing_pquota_is_refused(self):
        with patch.object(scratch, "read_mounts", return_value=self.mounts(root="/dev/sdb1")), \
                patch.object(scratch.storage.LinuxQuota, "state",
                             return_value={"accounting": True, "enforcement": True}), \
                patch.object(scratch.os.path, "exists", return_value=True), \
                patch.object(scratch.os, "statvfs", return_value=os.statvfs(tempfile.gettempdir())), \
                patch.object(scratch.subprocess, "run", return_value=type("R", (), {"returncode": 0})()):
            report = scratch.preflight("/data", "/dev/sdb1", "/opt/lab-storage/bin/quota-helper")
        self.assertFalse(report["ready"])
        self.assertTrue(any("system disk" in blocker for blocker in report["blockers"]))
        with patch.object(scratch, "read_mounts", return_value=self.mounts(data_options="rw,relatime")), \
                patch.object(scratch.storage.LinuxQuota, "state",
                             return_value={"accounting": True, "enforcement": True}), \
                patch.object(scratch.os.path, "exists", return_value=True), \
                patch.object(scratch.os, "statvfs", return_value=os.statvfs(tempfile.gettempdir())), \
                patch.object(scratch.subprocess, "run", return_value=type("R", (), {"returncode": 0})()):
            report = scratch.preflight("/data", "/dev/sdb1", "/opt/lab-storage/bin/quota-helper")
        self.assertFalse(report["ready"])
        self.assertTrue(any("project quota" in blocker for blocker in report["blockers"]))


class AllocationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "scratch"
        self.backend = FakeQuota()
        self.tree = scratch.storage.Tree(os.getuid())

    def test_plan_mode_changes_nothing(self):
        report = scratch.allocate(Args(root=str(self.root)), self.backend, self.tree)
        self.assertEqual(report["mode"], "plan")
        self.assertEqual(report["allocation"]["project_id"], 500000)
        self.assertFalse(self.root.exists())
        self.assertEqual(self.backend.published, [])

    def test_execute_creates_a_quota_limited_directory_and_pinned_volumes(self):
        report = scratch.allocate(Args(root=str(self.root), execute=True), self.backend, self.tree)
        self.assertEqual(report["mode"], "execute")
        self.assertEqual(report["allocation"]["state"], "READY")
        directory = self.root / WORKSPACE
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.backend.published, [10000])
        self.assertEqual(self.backend.quota(500000)["blocks"], 200 * 1024)
        self.assertEqual(self.backend.quota(500000)["inodes"], 100000)
        registry = json.loads((self.root / ".control/scratch-registry.json").read_text())
        self.assertEqual(registry["allocations"][WORKSPACE]["project_id"], 500000)
        pv, pvc = report["manifests"]["items"]
        self.assertEqual(pv["spec"]["local"]["path"], str(directory))
        self.assertEqual(pv["spec"]["nodeAffinity"]["required"]["nodeSelectorTerms"][0]["matchExpressions"][0]["values"],
                         ["lab-t4-01"])
        self.assertEqual(pv["spec"]["persistentVolumeReclaimPolicy"], "Delete")
        self.assertEqual(pvc["spec"]["volumeName"], pv["metadata"]["name"])
        self.assertEqual(pvc["metadata"]["namespace"], "u-" + WORKSPACE.replace("-", ""))

    def test_failure_before_limit_leaves_no_published_directory(self):
        self.backend.fail_limit = True
        with self.assertRaises(RuntimeError):
            scratch.allocate(Args(root=str(self.root), execute=True), self.backend, self.tree)
        self.assertEqual(self.backend.published, [])
        directory = self.root / WORKSPACE
        self.assertTrue(directory.is_dir())
        self.assertEqual(list(directory.iterdir()), [])
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)

    def test_existing_non_empty_directory_is_not_adopted(self):
        self.root.mkdir(mode=0o711)
        (self.root / WORKSPACE).mkdir(mode=0o700)
        (self.root / WORKSPACE / "data").write_text("keep")
        with self.assertRaises(ValueError):
            scratch.allocate(Args(root=str(self.root), execute=True), self.backend, self.tree)
        self.assertEqual((self.root / WORKSPACE / "data").read_text(), "keep")

    def test_reclaim_refuses_when_the_directory_is_open(self):
        scratch.allocate(Args(root=str(self.root), execute=True), self.backend, self.tree)
        handle = open(self.root / WORKSPACE / "busy", "w")
        self.addCleanup(handle.close)
        with patch.object(scratch, "open_files", return_value={"openDescriptors": 1, "scanComplete": True}):
            with self.assertRaises(ValueError):
                scratch.reclaim(Args(root=str(self.root), execute=True))
        self.assertTrue((self.root / WORKSPACE).exists())

    def test_reclaim_moves_to_trash_without_deleting(self):
        scratch.allocate(Args(root=str(self.root), execute=True), self.backend, self.tree)
        with patch.object(scratch, "open_files", return_value={"openDescriptors": 0, "scanComplete": True}):
            report = scratch.reclaim(Args(root=str(self.root), execute=True))
        self.assertFalse((self.root / WORKSPACE).exists())
        self.assertTrue(Path(report["movedTo"]).is_dir())
        registry = json.loads((self.root / ".control/scratch-registry.json").read_text())
        self.assertEqual(registry["allocations"][WORKSPACE]["state"], "RECLAIMED")


if __name__ == "__main__":
    unittest.main()

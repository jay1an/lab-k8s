"""Keep quota host checks independent from any tenant or worker configuration."""
from contextlib import ExitStack
import json
from pathlib import Path
from types import SimpleNamespace
import subprocess
import unittest
from unittest.mock import patch

from test_storage import cli, example


def filesystem(**overrides):
    return {"target": "/mnt/lab-data", "source": "/dev/example", "fstype": "ext4",
            "options": "rw,relatime,prjquota", "fsroot": "/",
            "uuid": example()["filesystem_uuid"], **overrides}


def mount_response(fs):
    return json.dumps({"filesystems": [fs]}).encode()


class HostPreflightTests(unittest.TestCase):
    def setUp(self):
        patches = ExitStack()
        self.addCleanup(patches.close)
        patches.enter_context(patch.object(cli.platform, "system", return_value="Linux"))
        patches.enter_context(patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=3)))
        patches.enter_context(patch.object(Path, "is_block_device", return_value=True))
        patches.enter_context(patch.object(cli.shutil, "disk_usage", return_value=SimpleNamespace(free=123456)))

    def test_host_quota_ready_without_active_nfs_or_tenant_config(self):
        fs = filesystem()
        with patch.object(cli, "run", side_effect=[mount_response(fs), b"Filesystem features: extents project quota\n"]), \
             patch.object(cli, "protected_helper") as protected, patch.object(cli, "LinuxQuota") as quota:
            quota.return_value.state.return_value = {"accounting": True, "enforcement": True}
            helper = Path("/opt/lab-storage/quota-helper")
            report = cli.host_preflight(fs["target"], helper)
        self.assertTrue(report["hostQuotaReady"])
        self.assertTrue(report["readOnly"])
        self.assertFalse(report["checks"]["nfsServiceActive"])
        self.assertEqual(report["blockers"], [])
        protected.assert_called_once_with(helper)
        quota.assert_called_once_with(helper, fs["source"])

    def test_mount_flags_and_kernel_enforcement_are_independent(self):
        fs = filesystem(options="rw,relatime")
        unreadable = subprocess.CalledProcessError(1, ["tune2fs"])
        with patch.object(cli, "run", side_effect=[mount_response(fs), unreadable]), \
             patch.object(cli, "protected_helper"), patch.object(cli, "LinuxQuota") as quota:
            quota.return_value.state.return_value = {"accounting": True, "enforcement": False}
            report = cli.host_preflight(fs["target"], Path("/opt/lab-storage/quota-helper"))
        self.assertFalse(report["hostQuotaReady"])
        self.assertIn("prjquota mount option missing", report["blockers"])
        self.assertIn("ext4 features unreadable; administrator inspection required", report["blockers"])
        self.assertIn("project quota accounting/enforcement not active", report["blockers"])
        quota.return_value.state.assert_called_once_with()

    def test_directory_preflight_rejects_different_disk_before_running_helper(self):
        c = example()
        fs = filesystem(uuid="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
        with patch.object(cli, "run", return_value=mount_response(fs)) as run, \
             patch.object(cli, "LinuxQuota") as quota:
            report = cli.preflight(c, Path("/opt/lab-storage/quota-helper"))
        self.assertFalse(report["hostQuotaReady"])
        self.assertFalse(report["directoryPreparationReady"])
        self.assertIn("mount/type/device/UUID mismatch", report["blockers"])
        self.assertEqual(run.call_count, 1)
        quota.assert_not_called()

    def test_host_rejects_bind_mount_as_device_root(self):
        fs = filesystem(fsroot="/elsewhere")
        with patch.object(cli, "run", return_value=mount_response(fs)) as run:
            report = cli.host_preflight(fs["target"])
        self.assertFalse(report["hostQuotaReady"])
        self.assertEqual(run.call_count, 1)

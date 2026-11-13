"""Offline conversion must be gated by identity, backup verification and unmount."""
from contextlib import ExitStack, redirect_stdout
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "offline_repair", Path(__file__).resolve().parents[1] / "offline-ext4-repair.py"
)
repair = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repair)


class RepairTests(unittest.TestCase):
    def test_fstab_changes_only_reviewed_mount_and_rejects_duplicate_or_drift(self):
        original = b"# example\nUUID=root / ext4 defaults 0 1\nUUID=sample\t/lab-data ext4 defaults 0 1 # archive\n"
        changed = original.replace(b"/lab-data ext4 defaults", b"/lab-data ext4 defaults,prjquota")
        self.assertEqual(repair.fstab_with_quota(original, "/lab-data", "UUID=sample"), changed)
        for rejected in (changed, original + original, original.replace(b"UUID=sample", b"UUID=wrong")):
            with self.assertRaises(RuntimeError):
                repair.fstab_with_quota(rejected, "/lab-data", "UUID=sample")

    def exercise(self, failure=None):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as mocks, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            run_dir = root / "backup"
            run_dir.mkdir()
            helper = root / "helper"
            helper.write_bytes(b"synthetic helper")
            sample = b"synthetic encrypted backup"
            digest = lambda data: hashlib.sha256(data).hexdigest()
            plan = {"mountpoint": "/lab-data", "device": str(root / "mock-device"), "release": "test",
                    "helperSha256": digest(helper.read_bytes()), "backupSample": "example.cms",
                    "backupSampleSha256": digest(sample)}
            fstab = root / "fstab"
            fstab.write_bytes(b"old")
            operations = []

            def command(args, **_):
                operations.append(args[0])
                if args[0] == "rsync":
                    (run_dir / "data/example.cms").write_bytes(sample)
                if args[0] == "e2fsck" and failure == "fsck":
                    raise RuntimeError("filesystem check failed")

            def comparison(*_):
                operations.append("compare")
                if failure == "backup":
                    raise RuntimeError("backup differs")

            device = Path(plan["device"])
            original_stat = Path.stat

            def path_stat(path, *args, **kwargs):
                if path == device:
                    return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=os.makedev(8, 1))
                return original_stat(path, *args, **kwargs)

            values = ([{"options": "ro"}, {"options": "ro"}, {"options": "rw"}]
                      if failure == "backup" else [{"options": "ro"}, {"options": "rw,prjquota"}])
            mocks.enter_context(patch.object(repair, "FSTAB", fstab))
            mocks.enter_context(patch.object(repair, "preflight", return_value=({"maj:min": "8:1"}, b"old", b"new", 0, 0)))
            mocks.enter_context(patch.object(repair, "check_quota_features"))
            mocks.enter_context(patch.object(repair, "safe_backup_dir", return_value=run_dir))
            cron = mocks.enter_context(patch.object(repair, "suspend"))
            mocks.enter_context(patch.object(repair, "drain_backup"))
            mocks.enter_context(patch.object(repair, "require_idle"))
            mocks.enter_context(patch.object(repair, "data_mount", side_effect=values))
            mocks.enter_context(patch.object(repair, "visible_mounts", return_value=set()))
            mocks.enter_context(patch.object(Path, "stat", path_stat))
            mocks.enter_context(patch.object(repair, "run", side_effect=command))
            mocks.enter_context(patch.object(repair, "compare_backup", side_effect=comparison))
            mocks.enter_context(patch.object(repair, "read", return_value='{"accounting":true,"enforcement":true}'))
            persist = mocks.enter_context(patch.object(repair, "atomic_fstab"))

            expected_cron = [(False, True), (True, False)]
            if failure == "backup":
                with self.assertRaisesRegex(RuntimeError, "backup differs"):
                    repair.perform(plan, helper)
                self.assertEqual(operations, ["mount", "rsync", "compare", "mount"])
                persist.assert_not_called()
            elif failure == "fsck":
                with self.assertRaisesRegex(RuntimeError, "filesystem check failed"):
                    repair.perform(plan, helper)
                self.assertEqual(operations, ["mount", "rsync", "compare", "sync", "umount", "e2fsck"])
                persist.assert_not_called()
                expected_cron = [(False, True)]
            else:
                repair.perform(plan, helper)
                self.assertEqual(operations, ["mount", "rsync", "compare", "sync", "umount",
                                             "e2fsck", "tune2fs", "e2fsck", "mount", "compare", "systemctl"])
                persist.assert_called_once_with(b"old", b"new")
            self.assertEqual([call.args[1:] for call in cron.call_args_list],
                             expected_cron)

    def test_backup_difference_restores_online_state_and_blocks_conversion(self):
        self.exercise("backup")

    def test_failed_offline_check_leaves_schedule_paused_and_blocks_conversion(self):
        self.exercise("fsck")

    def test_verified_copy_and_offline_check_precede_conversion(self):
        self.exercise()

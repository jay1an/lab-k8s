"""The archive must never fall back to a directory on / or a network share."""

from pathlib import Path
from types import SimpleNamespace
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import archive_disk as disk


class OfflineVolume(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.base = root / 'archives'
        self.base.mkdir(mode=0o700)
        self.enterContext(patch.object(disk, 'DISK', root))
        self.enterContext(patch.object(disk, 'ROOT', self.base))

    def test_subpath_must_be_private_and_direct(self):
        d = self.base / 'service-releases'
        d.mkdir(mode=0o700)
        disk.check_private(d)
        d.chmod(0o755)
        with self.assertRaises(RuntimeError):
            disk.check_private(d)
        d.chmod(0o700)
        (self.base / 'alias').symlink_to(d)
        with self.assertRaises(RuntimeError):
            disk.check_private(self.base / 'alias')
        with self.assertRaises(RuntimeError):
            disk.check_private(self.base.parent)

    def test_no_mount_root_disk_or_nfs(self):
        self.enterContext(patch.object(disk.socket, 'gethostname', return_value='lab-control-01'))
        self.enterContext(patch.object(disk.os, 'getuid', return_value=1000))
        mounted = self.enterContext(patch.object(Path, 'is_mount', return_value=False))
        mountinfo = self.enterContext(patch.object(disk.subprocess, 'check_output'))
        with self.assertRaisesRegex(RuntimeError, 'independent'):
            disk.check_volume()
        mounted.return_value = True
        # CI can place the test workspace on a different disk from /.
        with (patch.object(Path, 'resolve', return_value=disk.DISK),
              patch.object(Path, 'stat', return_value=SimpleNamespace(st_dev=1)),
              self.assertRaisesRegex(RuntimeError, 'independent')):
            disk.check_volume()
        mountinfo.assert_not_called()
        with (patch.object(Path, 'resolve', return_value=disk.DISK),
              patch.object(Path, 'stat', side_effect=[SimpleNamespace(st_dev=3), SimpleNamespace(st_dev=1)])):
            mountinfo.return_value = 'storage:/files nfs4'
            with self.assertRaisesRegex(RuntimeError, 'local ext4'):
                disk.check_volume()

    def test_private_directory_on_separate_local_ext4_volume(self):
        with (patch.object(disk.socket, 'gethostname', return_value='lab-control-01'),
              patch.object(disk.os, 'getuid', return_value=1000),
              patch.object(Path, 'resolve', return_value=disk.DISK),
              patch.object(Path, 'is_mount', return_value=True),
              patch.object(Path, 'stat', side_effect=[SimpleNamespace(st_dev=3), SimpleNamespace(st_dev=1)]),
              patch.object(disk.subprocess, 'check_output', return_value='/dev/sda1 ext4\n'),
              patch.object(disk, 'check_private') as check):
            disk.check_volume()
        check.assert_called_once_with(self.base)


if __name__ == '__main__':
    unittest.main()

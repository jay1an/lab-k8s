"""Local tests must only use a private directory on an independent data disk."""
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local import scratch


class Scratch(unittest.TestCase):
    def test_do_not_replace_missing_mount_or_use_system_disk(self):
        with tempfile.TemporaryDirectory() as wd:
            root = Path(wd)
            self.assertFalse(scratch.data_disk_available(root / 'missing'))
            self.assertFalse((root / 'missing').exists())
            with patch.object(Path, 'is_mount', return_value=False):
                self.assertFalse(scratch.data_disk_available(root))
            link = root / 'link'
            link.symlink_to(root)
            self.assertFalse(scratch.data_disk_available(link))

    def test_use_private_subdirectory_then_remove_only_it(self):
        with tempfile.TemporaryDirectory() as wd, patch.object(scratch, 'DATA_DISK', Path(wd)), \
                patch.object(scratch, 'data_disk_available', return_value=True), \
                patch.object(scratch.socket, 'gethostname', return_value='lab-control-01'), \
                patch.dict(os.environ, {}, clear=True):
            with scratch.temporary('unit-') as location:
                path = Path(location)
                self.assertEqual(path.parent, Path(wd))
                self.assertEqual(path.stat().st_mode & 0o777, 0o700)
            self.assertTrue(Path(wd).is_dir())
            self.assertFalse(path.exists())
            os.environ['TMPDIR'] = wd
            self.assertIsNone(scratch.scratch_parent())

    def test_other_hosts_keep_their_default(self):
        with patch.object(scratch.socket, 'gethostname', return_value='not-a-control-node'), \
                patch.object(scratch, 'data_disk_available') as check:
            self.assertIsNone(scratch.scratch_parent())
            check.assert_not_called()

    def test_fixture_prefers_memory_only_with_headroom_on_control_01(self):
        with (
            patch.object(scratch, 'scratch_parent', return_value=Path('/alternative')),
            patch.object(scratch.socket, 'gethostname', return_value='lab-control-01') as name,
            patch.object(scratch.os, 'access', return_value=True),
            patch.object(Path, 'is_mount', return_value=True),
            patch.object(Path, 'resolve', return_value=scratch.RAM),
            patch.object(scratch.shutil, 'disk_usage', return_value=SimpleNamespace(free=6 * scratch.GIB)) as space,
            patch.object(scratch, 'memory_headroom', return_value=10 * scratch.GIB) as headroom,
        ):
            self.assertEqual(scratch.fixture_parent(scratch.Fixture.CLOUD), scratch.RAM)
            headroom.return_value = 7 * scratch.GIB
            self.assertEqual(scratch.fixture_parent(scratch.Fixture.CLOUD), Path('/alternative'))
            self.assertEqual(scratch.fixture_parent(scratch.Fixture.POSTGRES), scratch.RAM)
            headroom.return_value = 5 * scratch.GIB
            self.assertEqual(scratch.fixture_parent(scratch.Fixture.POSTGRES), Path('/alternative'))
            headroom.return_value = 10 * scratch.GIB
            space.return_value = SimpleNamespace(free=scratch.GIB)
            self.assertEqual(scratch.fixture_parent(scratch.Fixture.CLOUD), Path('/alternative'))
            self.assertEqual(scratch.fixture_parent(scratch.Fixture.POSTGRES), Path('/alternative'))
            space.side_effect = OSError('no mount available')
            self.assertEqual(scratch.fixture_parent(scratch.Fixture.CLOUD), Path('/alternative'))
            name.return_value = 'other'
            self.assertEqual(scratch.fixture_parent(scratch.Fixture.CLOUD), Path('/alternative'))

    def test_memory_limit_of_parent_cgroup_wins(self):
        paths = {
            '/proc/meminfo': 'MemAvailable: 10485760 kB',
            '/proc/self/cgroup': '0::/user.slice/session',
            '/sys/fs/cgroup/user.slice/session/memory.max': 'max',
            '/sys/fs/cgroup/user.slice/memory.max': str(9 * scratch.GIB),
            '/sys/fs/cgroup/user.slice/memory.current': str(3 * scratch.GIB),
        }
        with patch.object(Path, 'read_text', lambda path: paths[str(path)]):
            self.assertEqual(scratch.memory_headroom(), 6 * scratch.GIB)

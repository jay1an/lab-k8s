"""Local tests must only use a private directory on an independent data disk."""
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local import isolated, scratch


class ReviewBuildCache(unittest.TestCase):
    def setUp(self):
        self.disk = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.disk / 'operator'
        self.default = self.home / '.cache' / 'go-build'
        self.private = self.disk / '.lab-review-go-build'
        self.enterContext(patch.dict(os.environ, {'HOME': str(self.home), 'PATH': '/bin'}, clear=True))
        self.enterContext(patch.object(scratch, 'DATA_DISK', self.disk))
        self.available = self.enterContext(patch.object(scratch, 'data_disk_available', return_value=True))
        self.name = self.enterContext(patch.object(scratch.socket, 'gethostname', return_value='lab-control-01'))

    def review(self):
        with tempfile.TemporaryDirectory(dir=self.disk) as work:
            return isolated.review_environment(work)

    def test_only_reuse_private_directory_on_eligible_data_disk(self):
        env = self.review()
        self.assertEqual(Path(env['GOCACHE']), self.private)
        self.assertEqual(self.private.stat().st_mode & 0o777, 0o700)
        self.assertEqual(Path(env['GOMODCACHE']), self.home / 'go/pkg/mod')
        self.assertEqual(Path(env['npm_config_cache']), self.home / '.npm')
        marker = self.private / 'present'
        marker.touch()
        self.assertEqual(self.review()['GOCACHE'], env['GOCACHE'])
        self.assertTrue(marker.exists())
        self.assertFalse(self.default.exists())

    def test_caller_supplied_caches_and_temp_dirs_take_precedence(self):
        for name, value, want in (
            ('GOCACHE', '/other', '/other'),
            ('XDG_CACHE_HOME', '/cache', '/cache/go-build'),
            ('TMPDIR', str(self.disk), str(self.default)),
        ):
            with self.subTest(name=name), patch.dict(os.environ, {name: value}):
                self.assertEqual(self.review()['GOCACHE'], want)
                self.assertFalse(self.private.exists())

    def test_keep_default_when_unavailable_or_not_selected(self):
        with tempfile.TemporaryDirectory(dir=self.home.parent) as other:
            with tempfile.TemporaryDirectory(dir=other) as work:
                self.assertEqual(Path(isolated.review_environment(work)['GOCACHE']), self.default)
        self.available.return_value = False
        self.assertEqual(Path(self.review()['GOCACHE']), self.default)
        self.available.return_value = True
        self.name.return_value = 'dev'
        self.assertEqual(Path(self.review()['GOCACHE']), self.default)
        self.assertFalse(self.private.exists())

    def test_reject_link_and_nonprivate_cache_without_changing_them(self):
        self.home.mkdir(mode=0o700)
        self.private.symlink_to(self.home)
        with self.assertRaisesRegex(RuntimeError, 'GOCACHE'):
            self.review()
        self.assertTrue(self.private.is_symlink())
        self.assertFalse(any(self.home.iterdir()))
        self.private.unlink()
        self.private.mkdir()
        self.private.chmod(0o750)
        with self.assertRaisesRegex(RuntimeError, 'GOCACHE'):
            self.review()
        self.assertEqual(self.private.stat().st_mode & 0o777, 0o750)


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

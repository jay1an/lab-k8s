"""Build and archive paths under a synthetic operator checkout, with no cluster access."""

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import archive_disk as disk
import build_history
import release_cache
from releases import build


class ServicePrograms(unittest.TestCase):
    app = 'lab-runtime'
    revision = 'b' * 40
    name = app + '-' + revision[:12]
    data = b'fixed binary'
    digest = hashlib.sha256(data).hexdigest()

    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.legacy = base / 'target' / 'r58'
        self.legacy.mkdir(parents=True)
        self.disk = base / 'data'
        self.root = self.disk / 'lab-assets' / 'offline-builds'
        self.root.mkdir(mode=0o700, parents=True)
        self.scratch = self.root / 'generated'
        self.scratch.mkdir(mode=0o700)
        self.folder = self.root / 'service-programs'
        self.file = self.folder / self.name
        self.enterContext(patch.multiple(disk, ROOT=self.root, DISK=self.disk, CONTROL_TARGET=self.legacy))
        self.enterContext(patch.object(build, 'target', self.legacy))
        self.enterContext(patch.object(release_cache, 'TARGET', self.legacy.parent))
        self.volume = self.enterContext(patch.object(disk, 'check_volume'))
        self.host = self.enterContext(patch.object(disk.socket, 'gethostname', return_value='lab-control-01'))
        self.enterContext(patch.dict(os.environ, {'PATH': '/bin'}, clear=True))

    def install(self, **options):
        with patch.object(build, 'compile_program', **options) as compile_program, patch('builtins.print'):
            result = build.program(self.app, self.revision, self.digest)
            self.assertEqual(result, self.data)
        return compile_program

    def test_only_programs_move_and_the_retirement_check_reads_the_same_file(self):
        lock = self.legacy / 'trial.lock'
        lock.touch()
        inode = lock.stat().st_ino
        old = self.legacy / self.name
        old.write_bytes(self.data)
        self.assertFalse(release_cache.matches_local_build(self.app, self.data))
        self.assertFalse(self.folder.exists())  # a preview is read-only
        compiled = self.install(return_value=self.data)
        env = compiled.call_args.kwargs['env']
        self.assertEqual(Path(env['TMPDIR']), self.scratch)
        self.assertEqual(Path(env['GOCACHE']), self.root.parent / '.lab-review-go-build')
        self.assertEqual(self.folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o700)
        old.unlink()
        self.assertTrue(release_cache.matches_local_build(self.app, self.data))
        self.install(side_effect=AssertionError('unexpected rebuild')).assert_not_called()
        self.assertEqual(list(self.legacy.iterdir()), [lock])
        self.assertEqual(lock.stat().st_ino, inode)
        self.file.write_bytes(b'conflict')
        with self.assertRaisesRegex(RuntimeError, 'digest'):
            self.install(side_effect=AssertionError('overwrote conflicting release'))
        self.assertEqual(self.file.read_bytes(), b'conflict')

    def test_other_checkout_or_host_does_not_use_live_directory(self):
        copy = self.legacy.parent / 'another'
        self.assertEqual(disk.service_programs(copy), copy)
        self.host.return_value = 'workstation'
        self.assertEqual(disk.service_programs(self.legacy), self.legacy)
        self.volume.assert_not_called()

    def test_no_fallback_if_disk_disappears_during_build(self):
        def detach(*args, **kwargs):
            self.volume.side_effect = RuntimeError('disk detached')
            return self.data

        with self.assertRaisesRegex(RuntimeError, 'detached'):
            self.install(side_effect=detach)
        self.assertFalse(self.folder.exists())
        self.assertFalse((self.legacy / self.name).exists())

    def test_unsafe_directory_never_supplies_a_release(self):
        self.folder.symlink_to(self.legacy)
        (self.legacy / self.name).write_bytes(self.data)
        with self.assertRaisesRegex(RuntimeError, 'private'):
            release_cache.matches_local_build(self.app, self.data)
        with self.assertRaisesRegex(RuntimeError, 'private'):
            self.install(side_effect=AssertionError('unexpected build'))
        self.folder.unlink()
        self.folder.mkdir(mode=0o700)
        self.folder.chmod(0o755)
        with self.assertRaisesRegex(RuntimeError, 'private'):
            self.install(side_effect=AssertionError('unexpected build'))

    def test_fast_inventory_and_full_verification_are_distinct(self):
        self.install(return_value=self.data)
        catalog = {self.name: dict(sha256=self.digest, source=self.revision, bytes=len(self.data))}
        receipt = self.root / 'service-programs-01.json'
        receipt.write_text(json.dumps(catalog))
        receipt.chmod(0o600)
        self.enterContext(patch.multiple(
            build_history, ARCHIVE=self.root / 'retained', PROGRAMS_SHA256=hashlib.sha256(receipt.read_bytes()).hexdigest()
        ))
        self.assertEqual(build_history.verify_service_programs(content=True), 1)
        (self.folder / (self.app + '-' + 'c' * 12)).touch()
        self.file.write_bytes(b'x' * len(self.data))
        with patch.object(build_history, '_hash', side_effect=AssertionError('read body')):
            self.assertEqual(build_history.verify_service_programs(content=False), 1)
        with self.assertRaisesRegex(RuntimeError, 'service program changed'):
            build_history.verify_service_programs(content=True)
        self.file.chmod(0o755)
        with self.assertRaisesRegex(RuntimeError, 'invalid service program'):
            build_history.verify_service_programs(content=False)

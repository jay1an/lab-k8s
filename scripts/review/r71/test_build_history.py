"""No cluster, project files, mount or privileges are needed for these fixtures."""

from pathlib import Path
import hashlib
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import build_history as history


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.lab = self.root / 'lab'
        self.lab.mkdir()
        self.objects = self.root / 'objects'
        self.objects.mkdir()
        self.rows = {}
        self.archive = history.Archive(self.lab, self.root, self.rows)
        capacity = patch.object(history.shutil, 'disk_usage')
        self.capacity = capacity.start()
        self.addCleanup(capacity.stop)
        self.capacity.return_value.free = 100 << 30

    def archive_file(self, name='old.tar'):
        path = self.lab / name
        path.write_bytes(b'valid old file')
        path.chmod(0o640)
        row = self.rows[name] = history.inspect(path)
        obj = self.objects / row['sha256']
        path.rename(obj)
        obj.chmod(0o440)
        path.symlink_to(obj)
        return path, obj

    def test_verify_checks_local_operator_profile_and_executable_separately(self):
        with (patch.object(history.operator_site, 'local_user', return_value='fixture'),
              patch.object(history.operator_site, 'read') as profile):
            history.verify_operator()
            profile.assert_called_once_with('fixture', history.LAB / 'development')
            profile.return_value.check_binary.assert_called_once_with()
            profile.side_effect = RuntimeError('unexpected operator path')
            with self.assertRaisesRegex(RuntimeError, 'operator path'):
                history.verify_operator()

    def test_catalog_is_pinned_and_private(self):
        data = b'{"version":1,"paths":{"old":{}}}'
        receipt = self.root / 'catalog.json'
        receipt.write_bytes(data)
        receipt.chmod(0o600)
        key = hashlib.sha256(data).hexdigest()
        self.assertIn('old', history._read_catalog(receipt, key))
        with self.assertRaises(RuntimeError):
            history._read_catalog(receipt, '0' * 64)
        receipt.chmod(0o644)
        with self.assertRaises(RuntimeError):
            history._read_catalog(receipt, key)

    def test_only_known_targets_and_unmodified_links(self):
        local, obj = self.archive_file()
        self.assertEqual(self.archive.verify(local.name, set()), 'linked')
        with self.assertRaisesRegex(RuntimeError, 'approved'):
            self.archive.restore('other')
        local.unlink()
        local.symlink_to(self.root / 'other')
        with self.assertRaisesRegex(RuntimeError, 'link'):
            self.archive.restore(local.name)
        self.assertEqual(local.readlink(), self.root / 'other')
        self.assertEqual(obj.read_bytes(), b'valid old file')

    def test_changed_archive_and_low_space_never_change_local_paths(self):
        local, obj = self.archive_file()
        self.capacity.return_value.free = 1
        with self.assertRaisesRegex(RuntimeError, 'space'):
            self.archive.restore(local.name)
        obj.chmod(0o640)
        obj.write_bytes(b'different')
        obj.chmod(0o440)
        with self.assertRaisesRegex(RuntimeError, 'changed'):
            self.archive.restore(local.name)
        self.assertEqual(local.readlink(), obj)

    def test_directory_modes_verified_including_the_executable_bit(self):
        local = self.lab / 'pack'
        (local / 'bin').mkdir(parents=True)
        exe = local / 'bin/tool'
        exe.write_bytes(b'script')
        exe.chmod(0o750)
        row = self.rows['pack'] = history.inspect(local)
        obj = self.objects / row['sha256']
        local.rename(obj)
        for p, mode, _ in reversed(row['metadata']):
            (obj / p).chmod(mode & 0o555)
        local.symlink_to(obj)
        self.addCleanup(lambda: [(obj / p).chmod(mode) for p, mode, _ in row['metadata']])
        (obj / 'bin/tool').chmod(0o440)
        with self.assertRaisesRegex(RuntimeError, 'changed'):
            self.archive.restore('pack')
        (obj / 'bin/tool').chmod(0o550)
        self.archive.restore('pack')
        self.assertFalse(local.is_symlink())
        self.assertEqual(history.inspect(local), row)
        self.assertEqual(self.archive.verify('pack', set()), 'local')

    def test_restore_aliases_keeps_old_hard_links_and_preserves_the_archive(self):
        local, obj = self.archive_file()
        peer = self.lab / 'second.tar'
        peer.symlink_to(obj)
        self.rows[local.name]['hardlinks'] = [local.name, peer.name]
        self.rows[peer.name] = self.rows[local.name].copy()
        self.archive.restore(peer.name)
        self.archive.restore(local.name)
        self.archive.restore(local.name)
        self.assertFalse(local.is_symlink())
        self.assertTrue(local.samefile(peer))
        self.assertFalse(local.samefile(obj))
        self.assertEqual(local.stat().st_mode & 0o777, 0o640)
        local.write_bytes(b'modified')
        with self.assertRaisesRegex(RuntimeError, 'restored'):
            self.archive.restore(local.name)
        self.assertEqual(obj.read_bytes(), b'valid old file')

    def test_no_links_or_special_files_inside_object(self):
        folder = self.root / 'pack'
        folder.mkdir()
        p = folder / 'payload'
        for create in (lambda: p.symlink_to(self.root), lambda: os.mkfifo(p)):
            create()
            with self.assertRaisesRegex(RuntimeError, 'regular'):
                history.inspect(folder)
            p.unlink()


if __name__ == '__main__':
    unittest.main()

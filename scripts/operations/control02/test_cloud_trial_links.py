import io
import os
from pathlib import Path
import runpy
import tarfile
import tempfile
import unittest
from unittest.mock import patch

trial = runpy.run_path(str(Path(__file__).with_name('cloud_trial_target.py')))


class ApplicationArchive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dest = self.root/'copy'
        self.dest.mkdir()

    def unpack(self, entries, prefixes=None):
        source = self.root/'app.tar.gz'
        with tarfile.open(source, 'w:gz') as archive:
            for name, kind, target in entries:
                item = tarfile.TarInfo(name)
                item.type = kind
                if kind == tarfile.REGTYPE:
                    item.size = len(target)
                    archive.addfile(item, io.BytesIO(target))
                else:
                    item.linkname = target
                    archive.addfile(item)
        with patch('builtins.print'):
            return trial['unpack'](source, self.dest, prefixes or {'_data'})

    def test_forward_links_and_container_absolute(self):
        self.assertEqual(self.unpack([
            ('_data/alias', tarfile.SYMTYPE, 'bin/tool'),
            ('_data/bin/tool', tarfile.SYMTYPE, '../occ'),
            ('_data/absolute', tarfile.SYMTYPE, '/var/www/html/occ'),
            ('_data/copy', tarfile.LNKTYPE, '_data/occ'),
            ('_data/occ', tarfile.REGTYPE, b'cli')]), 1)
        html = self.dest/'_data'
        for name in ('alias', 'bin/tool', 'absolute'):
            self.assertTrue((html/name).is_symlink())
            self.assertEqual((html/name).resolve(), html/'occ')
            self.assertFalse(os.path.isabs(os.readlink(html/name)))
        self.assertTrue((html/'copy').samefile(html/'occ'))

    def test_escape_via_link_then_parent(self):
        with self.assertRaisesRegex(RuntimeError, 'escapes root'):
            self.unpack([('_data/sub/back', tarfile.SYMTYPE, '..'),
                         ('_data/out', tarfile.SYMTYPE, 'sub/back/../outside')])

    def test_link_parent_cannot_redirect_write(self):
        with self.assertRaisesRegex(RuntimeError, 'overlapping'):
            self.unpack([('_data/link', tarfile.SYMTYPE, '../../'),
                         ('_data/link/file', tarfile.REGTYPE, b'no')])
        self.assertFalse((self.root/'file').exists())

    def test_cycle(self):
        with self.assertRaisesRegex(RuntimeError, 'cycle'):
            self.unpack([('_data/a',tarfile.SYMTYPE,'b'),('_data/b',tarfile.SYMTYPE,'a')])

    def test_hardlink_outside_html(self):
        with self.assertRaisesRegex(RuntimeError, 'outside'):
            self.unpack([('_data/copy',tarfile.LNKTYPE,'db')])

    def test_user_data_remains_strict(self):
        with self.assertRaisesRegex(RuntimeError, 'link in user data'):
            self.unpack([('archive/link',tarfile.SYMTYPE,'file')], {'archive'})

    def test_special(self):
        with self.assertRaisesRegex(RuntimeError, 'special archive entry'):
            self.unpack([('_data/pipe',tarfile.FIFOTYPE,'')])

    def test_budget(self):
        with patch.dict(trial['unpack'].__globals__, mib=1), self.assertRaisesRegex(
                RuntimeError, 'space budget'):
            self.unpack([('_data/big',tarfile.REGTYPE,b'x'*3001)])


if __name__ == '__main__':
    unittest.main()

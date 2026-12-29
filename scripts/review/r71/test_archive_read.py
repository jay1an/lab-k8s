"""Cache hints are local to already consumed offline bytes and never required for integrity."""

import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import archive_read
import build_history

WINDOW = 8192


class SequentialRead(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.archive = self.root / 'sealed' / 'objects'
        self.archive.mkdir(parents=True)
        self.path = self.archive / 'old.oci.tar'
        self.data = bytes(range(256)) * 90 + b'end'
        self.path.write_bytes(self.data)
        self.expected = hashlib.sha256(self.data).hexdigest()
        self.enterContext(patch.object(archive_read, 'WINDOW', WINDOW))
        self.enterContext(patch.object(os, 'POSIX_FADV_DONTNEED', 4, create=True))
        self.hint = self.enterContext(patch.object(os, 'posix_fadvise', create=True))

    def test_finished_ranges_and_padding_are_hashed_once(self):
        with self.path.open('rb') as source:
            reader = archive_read.ArchiveReader(source, checksum=True)
            fd = source.fileno()
            self.assertEqual(reader.read(WINDOW - 1), self.data[:WINDOW - 1])
            self.assertEqual(reader.read(0), b'')
            self.hint.assert_not_called()
            self.assertEqual(reader.read(7), self.data[WINDOW - 1:WINDOW + 6])
            self.assertEqual(reader.read(0), b'')
            self.hint.assert_called_once_with(fd, 0, WINDOW, os.POSIX_FADV_DONTNEED)
            self.assertEqual(reader.finish(), self.expected)
            self.assertEqual(reader.read(1), b'')
            self.assertEqual(self.hint.call_args_list, [
                call(fd, 0, WINDOW, os.POSIX_FADV_DONTNEED),
                call(fd, WINDOW, WINDOW, os.POSIX_FADV_DONTNEED),
                call(fd, 2 * WINDOW, len(self.data) - 2 * WINDOW, os.POSIX_FADV_DONTNEED),
            ])

    def test_optional_digest_does_not_change_consumer_bytes(self):
        with self.path.open('rb') as source:
            reader = archive_read.ArchiveReader(source, checksum=False)
            self.assertEqual(reader.read(WINDOW), self.data[:WINDOW])
            self.assertEqual(reader.read(-1), self.data[WINDOW:])
            with self.assertRaises(ValueError):
                reader.finish()

    def test_unsupported_advice_falls_back_and_io_errors_still_fail(self):
        self.hint.side_effect = OSError('unsupported')
        with self.path.open('rb') as source:
            reader = archive_read.ArchiveReader(source, checksum=True)
            reader.read(WINDOW)
            self.assertEqual(reader.finish(), self.expected)
            self.hint.assert_called_once()
        with self.path.open('rb') as source:
            reader = archive_read.ArchiveReader(source, checksum=True)
            with patch.object(source, 'read', side_effect=OSError('read failed')):
                with self.assertRaisesRegex(OSError, 'read failed'):
                    reader.finish()

    def test_small_partial_or_shared_inputs_receive_no_hints(self):
        small = self.root / 'small'
        small.write_bytes(b'a')
        with small.open('rb') as source:
            archive_read.ArchiveReader(source, checksum=True).finish()
        with self.path.open('rb') as source:
            source.seek(7)
            self.assertEqual(archive_read.ArchiveReader(source, checksum=True).finish(),
                             hashlib.sha256(self.data[7:]).hexdigest())
        os.link(self.path, self.root / 'another-link')
        with self.path.open('rb') as source:
            self.assertEqual(archive_read.ArchiveReader(source, checksum=True).finish(), self.expected)
        self.hint.assert_not_called()

    def test_materialized_copies_keep_normal_caching(self):
        local = self.root / 'runtime'
        local.write_bytes(self.data)
        with patch.object(build_history, 'ARCHIVE', self.archive):
            self.assertEqual(build_history._hash(local, local.stat()), self.expected)
            self.hint.assert_not_called()
            self.assertEqual(build_history._hash(self.path, self.path.stat()), self.expected)
            self.hint.assert_called()

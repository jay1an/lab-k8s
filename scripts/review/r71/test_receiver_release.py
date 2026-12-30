"""Dry local activation. No installed modules, network, timers or archival queue are used."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

OPS = Path(__file__).resolve().parents[2] / 'operations'
sys.path.insert(0, str(OPS))
import paper_receiver as receiver


class ReceiverRelease(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / 'paper_archive').mkdir(mode=0o755)
        self.entry = self.root / receiver.MODULE
        self.saved = self.root / receiver.SAVED
        self.source = receiver.SOURCE
        self.new = self.source.read_bytes()
        self.old = self.new + b'\n# local predecessor\n'
        self.enterContext(patch.object(receiver, 'OLD', receiver.digest(self.old)))
        files = {
            'paper_v2_runtime.py': (OPS / 'control02/paper_v2_runtime.py').read_bytes(),
            'paper_archive/__init__.py': (self.source.parent / '__init__.py').read_bytes(),
            'paper_archive/export.py': (self.source.parent / 'export.py').read_bytes(),
            receiver.MODULE: self.old,
        }
        for name, data in files.items():
            receiver.persist(self.root / name, data, replace=False)
        # Never execute subprocesses as an elevated account in unit tests.
        if os.geteuid() == 0:
            self.enterContext(patch.object(receiver.subprocess, 'run'))

    def run_action(self, action):
        receiver.update(self.root, os.getuid(), self.source, action)

    def test_check_install_and_rollback(self):
        self.run_action('check')
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.entry.read_bytes(), self.old)
        with self.entry.open('rb') as running:
            self.run_action('install')
            self.assertEqual(running.read(), self.old)
        self.assertEqual(self.saved.read_bytes(), self.old)
        self.assertEqual(self.entry.read_bytes(), self.new)
        first = self.entry.stat().st_ino
        with patch.object(receiver, 'rehearse'):
            self.run_action('install')
            self.assertEqual(self.entry.stat().st_ino, first)
            self.run_action('rollback')
            self.run_action('rollback')
            self.assertEqual(self.entry.read_bytes(), self.old)
            self.run_action('install')
        self.assertEqual(self.entry.read_bytes(), self.new)

    def test_failures_before_rename_keep_original(self):
        with patch.object(receiver, 'rehearse', side_effect=ValueError), self.assertRaises(ValueError):
            self.run_action('install')
        self.assertFalse(self.saved.exists())
        with patch.object(receiver, 'rehearse'), patch.object(os, 'replace', side_effect=OSError):
            with self.assertRaises(OSError):
                self.run_action('install')
        self.assertEqual(self.entry.read_bytes(), self.old)
        self.assertEqual(self.saved.read_bytes(), self.old)
        self.assertFalse(list(self.entry.parent.glob('.paper-*')))
        with patch.object(receiver, 'rehearse'):
            self.run_action('install')
            self.saved.write_bytes(b'different')
            with self.assertRaisesRegex(RuntimeError, 'unexpected contents'):
                self.run_action('rollback')
            self.assertEqual(self.entry.read_bytes(), self.new)

    def test_unsafe_path_or_unrecognized_image(self):
        alternate = self.entry.parent / 'archive.so'
        alternate.touch()
        with self.assertRaisesRegex(RuntimeError, 'unexpected receiver file'):
            self.run_action('install')
        alternate.unlink()
        self.entry.chmod(0o664)
        with self.assertRaisesRegex(RuntimeError, 'owner or mode'):
            self.run_action('install')
        self.entry.chmod(0o644)
        with self.assertRaisesRegex(RuntimeError, 'unexpected contents'):
            receiver.update(self.root, os.getuid(), self.entry, 'install')
        self.saved.symlink_to(self.source)
        with self.assertRaises(OSError):
            self.run_action('install')
        self.assertEqual(self.entry.read_bytes(), self.old)

    def test_operator_lock(self):
        def concurrent_attempt(_):
            with ThreadPoolExecutor(max_workers=1) as pool:
                with self.assertRaises(BlockingIOError):
                    pool.submit(self.run_action, 'check').result(timeout=3)

        with patch.object(receiver, 'rehearse', side_effect=concurrent_attempt):
            self.run_action('install')
        self.assertEqual(self.entry.read_bytes(), self.new)

    def test_check_requires_the_original_rollback_bytes_after_install(self):
        with patch.object(receiver, 'rehearse'):
            self.run_action('install')
        self.saved.unlink()
        with self.assertRaisesRegex(RuntimeError, 'missing receiver rollback copy'):
            self.run_action('check')
        receiver.persist(self.saved, b'different', replace=False)
        with self.assertRaisesRegex(RuntimeError, 'unexpected contents'):
            self.run_action('check')
        self.assertEqual(self.entry.read_bytes(), self.new)


if __name__ == '__main__':
    unittest.main()

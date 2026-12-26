"""Timeout, contention, and failure boundaries for interactive operations."""

from contextlib import redirect_stderr
import fcntl
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from maintenance_lock import maintenance


class MaintenanceLock(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.one, self.two = (Path(directory) / name for name in ('first', 'second'))
        self.output = self.enterContext(redirect_stderr(io.StringIO()))

    def test_finishes_after_worker_drops_shared_lock(self):
        self.two.touch(mode=0o600)
        with self.two.open('a') as worker:
            fcntl.flock(worker, fcntl.LOCK_SH)
            waits = []

            def tick(_delay):
                # Another operator can still use the first lock between attempts.
                with maintenance(self.one, timeout=0):
                    waits.append(1)
                if len(waits) == 2:
                    fcntl.flock(worker, fcntl.LOCK_UN)

            with patch('maintenance_lock.time.sleep', side_effect=tick):
                with maintenance(self.one, self.two):
                    self.assertEqual(len(waits), 2)
                    for path in (self.one, self.two):
                        with self.assertRaises(SystemExit), maintenance(path, timeout=0):
                            self.fail('overlapping operation')
        self.assertEqual(self.output.getvalue().count('等待'), 1)

    def test_timeout_releases_partial_set(self):
        with maintenance(self.two):
            with self.assertRaisesRegex(SystemExit, '尚未开始'), maintenance(self.one, self.two, timeout=0):
                self.fail('operation started before the lock was acquired')
            with maintenance(self.one, timeout=0):
                pass

    def test_io_error_inside_operation_never_retries(self):
        with patch('maintenance_lock.time.sleep') as wait:
            with self.assertRaisesRegex(BlockingIOError, 'other I/O'), maintenance(self.one):
                raise BlockingIOError('other I/O')
            wait.assert_not_called()
        with maintenance(self.one, timeout=0):
            pass

    def test_symlink_unsafe_permissions_and_duplicate(self):
        self.one.write_text('unchanged')
        self.two.symlink_to(self.one)
        with self.assertRaises(OSError), maintenance(self.two):
            self.fail('symlink')
        self.one.chmod(0o666)
        with self.assertRaises(SystemExit), maintenance(self.one):
            self.fail('unsafe permissions')
        with self.assertRaises(ValueError), maintenance(self.one, self.one):
            self.fail('duplicate')
        self.assertEqual(self.one.read_text(), 'unchanged')


if __name__ == '__main__':
    unittest.main()

"""Only a timer receipt, schedule and version are needed for this check."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from reader_release import application
from lab_health.coder_access import installation, receipt, scheduled


class ReaderHealth(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.now = datetime(2026, 12, 24, tzinfo=timezone.utc)
        self.script = self.folder / 'check.py'
        self.line = f'53 * * * * /usr/bin/python3 -IB {self.script} --apply'

    def test_only_one_active_schedule(self):
        self.assertTrue(scheduled('another job\n# ' + self.line + '\n' + self.line, self.script))
        for row in ('# ' + self.line, self.line + '\n' + self.line, self.line.replace('--apply', ''),
                    self.line.replace('53 *', '53 1'), self.line.replace(' -IB', '')):
            self.assertFalse(scheduled(row, self.script))

    @patch('lab_health.coder_access.subprocess.run')
    def test_changed_copy_or_missing_job_is_not_healthy(self, run):
        self.script.write_bytes(application())
        run.return_value.stdout = self.line
        self.assertEqual(next(installation(self.folder)).status, 'ok')
        self.script.write_text('not the reviewed version')
        self.assertEqual(next(installation(self.folder)).status, 'fail')
        self.script.unlink()
        run.return_value.stdout = ''
        self.assertEqual(next(installation(self.folder)).status, 'fail')

    def test_reader_is_a_standalone_isolated_python_application(self):
        import subprocess
        self.script.write_bytes(application())
        result = subprocess.run([sys.executable,'-IB',self.script,'--help'],cwd=self.folder,
                                check=True,capture_output=True,text=True)
        self.assertIn('--apply', result.stdout)

    def status(self, minutes=10, hours=96, action='skip'):
        stamp = (self.now - timedelta(minutes=minutes)).isoformat()
        end = (self.now + timedelta(hours=hours)).isoformat()
        (self.folder / 'last').write_text(f'{stamp} {action} expires={end} scopes=verified rollout=ready workspaces=200\n')
        return next(receipt(self.folder, self.now)).status

    def test_time_bounds_and_expiry(self):
        self.assertEqual(self.status(), 'ok')
        self.assertEqual(self.status(75, 49, 'renewed'), 'ok')
        self.assertEqual(self.status(76), 'warn')
        self.assertEqual(self.status(hours=48), 'warn')
        self.assertEqual(self.status(121), 'fail')
        self.assertEqual(self.status(hours=0), 'fail')
        self.assertEqual(self.status(-1), 'fail')

    def test_failure_and_incomplete_rotation_do_not_expose_a_receipt(self):
        record = self.folder / 'last'
        self.assertEqual(next(receipt(self.folder, self.now)).status, 'fail')
        self.assertEqual(self.status(), 'ok')
        original = record.read_text()
        for entry in ('FAIL private-message', original.replace('200', '503'), original.replace('ready', 'pending'),
                      original.replace('verified', 'error'), original.replace('expires=', 'expires=malformed')):
            record.write_text(entry)
            result = next(receipt(self.folder, self.now))
            self.assertEqual(result.status, 'fail')
            self.assertNotIn('private-message', result.detail)
        (self.folder / 'pending').touch()
        self.assertEqual(self.status(), 'fail')


if __name__ == '__main__':
    unittest.main()

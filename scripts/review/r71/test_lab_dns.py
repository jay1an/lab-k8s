"""Exercise recovery with temporary files only. Never start a service."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations/r73'))
import restore_lab_dns as dns


class Recovery(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.extra = root / 'listener'
        self.saved = root / 'saved'
        self.extra.write_text('listen-address=' + dns.V6)
        self.enterContext(patch.multiple(dns, EXTRA=self.extra, SAVED=self.saved))
        self.run_command = self.enterContext(patch.object(dns, 'run'))

    def test_save_only_failed_listener(self):
        dns.start_without_listener()
        self.assertFalse(self.extra.exists())
        self.assertEqual(self.saved.read_text(), 'listen-address=' + dns.V6)
        self.run_command.assert_called_with(dns.SYSTEMCTL, 'start', 'dnsmasq.service')

    def test_failed_start_restores_original(self):
        self.run_command.side_effect = ['', '', RuntimeError('failed')]
        with self.assertRaises(RuntimeError):
            dns.start_without_listener()
        self.assertEqual(self.extra.read_text(), 'listen-address=' + dns.V6)
        self.assertFalse(self.saved.exists())

    def test_existing_backup_preserved(self):
        self.saved.write_text('previous')
        with self.assertRaises(FileExistsError):
            dns.start_without_listener()
        self.assertEqual(self.saved.read_text(), 'previous')
        self.assertTrue(self.extra.exists())

    def test_running_resolver_is_only_checked(self):
        self.run_command.return_value = 'active'
        with patch.object(sys, 'argv', ['restore', '--apply']), \
             patch.object(dns.socket, 'gethostname', return_value='lab-control-01'), \
             patch.object(dns, 'addresses', return_value={dns.LOCAL}), \
             patch.object(dns, 'check_zone') as verify:
            dns.main()
            verify.assert_called_once()
        self.assertTrue(self.extra.exists())
        self.assertFalse(self.saved.exists())

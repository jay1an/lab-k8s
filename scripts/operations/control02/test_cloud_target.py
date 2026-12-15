from pathlib import Path
import runpy
import socket
import tempfile
import unittest
from unittest.mock import patch

target = runpy.run_path(str(Path(__file__).with_name('cloud_target.py')))


class Target(unittest.TestCase):
    def test_scope(self):
        old = '127.0.0.1 localhost\n192.168.1.205 lab-k8s-api\n'
        new = target['hosts_update'](old, ['cloud.lab.apple1ab.site'])
        self.assertTrue(new.startswith(old))
        self.assertEqual(len(new.splitlines()), 3)
        with self.assertRaises(RuntimeError):
            target['hosts_update'](new, ['cloud.lab.apple1ab.site'])

    def test_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            hosts = Path(tmp)/'hosts'
            hosts.write_text('127.0.0.1 localhost\n')
            def path(name):
                return Path(tmp)/Path(name).name
            def check(pin):
                if not pin:
                    self.assertIn('cloud.lab.apple1ab.site', hosts.read_text())
                    raise RuntimeError('test failure')
            with patch.dict(target['gateway'].__globals__, Path=path, check_web=check), \
                    patch.object(socket, 'getaddrinfo', side_effect=socket.gaierror()):
                with self.assertRaisesRegex(RuntimeError, 'test failure'):
                    target['gateway']()
            self.assertEqual(hosts.read_text(), '127.0.0.1 localhost\n')

    def test_no_override(self):
        with patch.dict(target['gateway'].__globals__, check_web=lambda pin: None), \
                patch.object(socket, 'getaddrinfo', return_value=[(0,0,0,'',('192.168.1.206',443))]):
            with self.assertRaisesRegex(RuntimeError, 'unexpected DNS'):
                target['gateway']()


if __name__ == '__main__':
    unittest.main()

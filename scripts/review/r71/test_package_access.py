"""Exercise the client with no repository, site packages or live network."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import package_access

# Run the archive in a fresh interpreter, denying all connections. The literal
# error below stands in for private details that must never appear in reports.
OFFLINE = """
import runpy, socket, ssl, sys
from unittest.mock import patch
errors = {'dns': socket.gaierror, 'tls': ssl.SSLCertVerificationError,
          'timeout': TimeoutError, 'server': ConnectionRefusedError}
error = errors[sys.argv.pop(1)]
sys.argv = sys.argv[1:]
with patch('socket.create_connection', side_effect=error('client-private-detail')):
    runpy.run_path(sys.argv[0], run_name='__main__')
"""


class Client(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)

    def test_only_the_anonymous_client_and_public_version_are_packaged(self):
        path = package_access.package(self.root)
        with ZipFile(path) as archive:
            self.assertCountEqual(archive.namelist(), [
                '__main__.py', 'lab_health/__init__.py', 'lab_health/edge.py',
                'lab_health/report.py', 'r71/__init__.py', 'r71/versions.py',
            ])
            pins = archive.read('r71/versions.py').decode().splitlines()
            self.assertEqual(pins, [f'PORTAL_DIGEST = {package_access.PORTAL_DIGEST!r}',
                                    f'PORTAL_REVISION = {package_access.PORTAL_REVISION!r}',
                                    f'PORTAL_SERIES = {package_access.PORTAL_SERIES!r}'])
        self.assertEqual(path.read_bytes(), package_access.client())
        self.assertEqual(package_access.package(self.root), path)
        path.write_bytes(b'other file')
        with self.assertRaises(FileExistsError):
            package_access.package(self.root)
        self.assertEqual(path.read_bytes(), b'other file')

    def test_same_portal_updated_client_keeps_both_files(self):
        first = package_access.package(self.root)
        original = first.read_bytes()
        with patch.object(package_access, 'client', return_value=original + b'new client'):
            second = package_access.package(self.root)
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), original)

    def test_standalone_brief_mode(self):
        path = package_access.package(self.root)
        process = subprocess.run([sys.executable, '-IBS', '-X', 'utf8', '-c', OFFLINE, 'dns',
                                  path.name, '--brief'], cwd=self.root, text=True, capture_output=True, timeout=8)
        self.assertEqual(process.returncode, 2, process.stderr)
        self.assertIn('0 项通过，0 项留意，4 项异常', process.stdout)
        self.assertIn('域名解析失败', process.stdout)
        self.assertNotIn('client-private-detail', process.stdout)

    def test_bad_pin_rejected_before_writing(self):
        with patch.object(package_access, 'PORTAL_REVISION', 'unknown'), self.assertRaises(ValueError):
            package_access.package(self.root)
        with patch.object(package_access, 'PORTAL_SERIES', 'invalid'), self.assertRaises(ValueError):
            package_access.package(self.root)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_client_distinguishes_failures_without_using_the_network(self):
        path = package_access.package(self.root)
        for problem, expected in [('dns', '域名解析失败'), ('tls', '证书校验失败'),
                                  ('timeout', '超时'), ('server', '连接被拒绝')]:
            with self.subTest(problem=problem):
                process = subprocess.run([
                    sys.executable, '-IBS', '-X', 'utf8', '-c', OFFLINE, problem, path.name, '--json',
                ], cwd=self.root, encoding='utf8', capture_output=True, timeout=8)
                self.assertEqual(process.returncode, 2, process.stderr)
                self.assertFalse(process.stderr)
                report = json.loads(process.stdout)
                self.assertEqual(report['counts'], {'ok': 0, 'warn': 0, 'fail': 4})
                self.assertTrue(all(expected in row['detail'] for row in report['results']))
                self.assertNotIn('client-private-detail', process.stdout)
        self.assertEqual(list(self.root.iterdir()), [path])

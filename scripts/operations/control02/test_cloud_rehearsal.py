import io
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag

cloud = runpy.run_path(str(Path(__file__).with_name('cloud_rehearsal.py')))


class Rehearsal(unittest.TestCase):
    def test_chunks(self):
        key = cloud['derive'](bytes(32), 'test')
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data = b'X' * (cloud['chunk'] + 5)
            info = cloud['save'](folder, key, 'app', io.BytesIO(data))
            out = io.BytesIO()
            cloud['recover'](folder, key, 'app', info, out)
            self.assertEqual(data, out.getvalue())
            last = folder/'app-00001.aes'
            last.write_bytes(last.read_bytes()[:-1])
            with self.assertRaises(InvalidTag):
                cloud['recover'](folder, key, 'app', info, io.BytesIO())
            last.unlink()
            with self.assertRaises(RuntimeError):
                cloud['recover'](folder, key, 'app', info, io.BytesIO())

    def test_tar(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/'_data').mkdir()
            (folder/'_data/config.php').write_bytes(b'fixture')
            data = subprocess.check_output(['tar', '-czf', '-', '-C', tmp, '_data'])
            info = cloud['save'](folder, bytes(32), 'app', io.BytesIO(data))
            cloud['tar_check'](folder, bytes(32), info)

    def test_cleanup_after_restore_failure(self):
        cid = 'a'*64
        calls = []

        def fake(cmd, *args):
            calls.append(cmd)
            if cmd[1] == 'create':
                return cid.encode()
            if 'pg_restore' in cmd:
                raise RuntimeError('fixture')
            return b''

        with patch.dict(cloud['restore'].__globals__, run=fake):
            with self.assertRaisesRegex(RuntimeError, 'fixture'):
                cloud['restore']('test', b'fixture', [])
        self.assertIn('--network=none', calls[0])
        self.assertIn('--tmpfs', calls[0])
        self.assertEqual(calls[-1][1:], ['rm', '-fv', cid])


if __name__ == '__main__':
    unittest.main()

import io
from pathlib import Path
import runpy
import subprocess
import tarfile
import tempfile
import unittest

files = runpy.run_path(str(Path(__file__).with_name('cloud_files.py')))
cloud = files['cloud']


class Files(unittest.TestCase):
    def test_readback(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in files['roots']:
                (base/name).mkdir()
            item = base/'archive'/'test file'
            item.write_bytes(b'example')
            raw = subprocess.check_output(['tar', '--one-file-system', '--numeric-owner',
                '--acls', '--xattrs', '-cf', '-', '-C', tmp, *files['roots']])
            key = cloud['derive'](bytes(32), 'files-fixture')
            info = cloud['save'](base, key, 'files', io.BytesIO(raw), limit=len(raw))
            buf = io.BytesIO()
            cloud['recover'](base, key, 'files', info, buf)
            buf.seek(0)
            self.assertEqual(files['extract'](buf, base/'restored'), (1, 7))
            cmd = ['tar', '--compare', '--numeric-owner', '-f', '-', '-C', tmp]
            subprocess.run(cmd, input=buf.getvalue(), check=True)
            item.write_bytes(b'changed')
            self.assertNotEqual(subprocess.run(cmd, input=raw, capture_output=True).returncode, 0)
            with self.assertRaises(RuntimeError):
                cloud['save'](base, key, 'limit', io.BytesIO(raw), limit=10)

    def test_unsafe_entries(self):
        for name, kind in [('archive/../../outside', tarfile.REGTYPE),
                           ('archive/link', tarfile.SYMTYPE), ('/absolute', tarfile.REGTYPE)]:
            raw = io.BytesIO()
            with tarfile.open(fileobj=raw, mode='w') as archive:
                entry = tarfile.TarInfo(name)
                entry.type = kind
                archive.addfile(entry)
            raw.seek(0)
            with tempfile.TemporaryDirectory() as tmp, self.assertRaises(RuntimeError):
                files['extract'](raw, Path(tmp))


if __name__ == '__main__':
    unittest.main()

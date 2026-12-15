from pathlib import Path
import hashlib
import io
import json
import runpy
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

t = runpy.run_path(str(Path(__file__).with_name('cloud_trial_target.py')))


class Trial(unittest.TestCase):
    def test_wire(self):
        parts = dict(db=b'dump', app=b'html', files=b'files')
        info = {k:[len(v),hashlib.sha256(v).hexdigest()] for k,v in parts.items()}
        raw = json.dumps(info).encode()+b'\n'+b''.join(parts.values())+b'END\n'
        with tempfile.TemporaryDirectory() as tmp:
            t['receive'](io.BytesIO(raw), Path(tmp))
            self.assertEqual((Path(tmp)/'files').read_bytes(), b'files')
        for invalid in [raw[:-5], raw[:-1], raw.replace(b'html', b'fake')]:
            with tempfile.TemporaryDirectory() as tmp, self.assertRaises(RuntimeError):
                t['receive'](io.BytesIO(invalid), Path(tmp))

    def test_unpack(self):
        for entry in ['_data/occ','_data/../bad','/etc/hosts','_data/link']:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/'archive'
                with tarfile.open(path, 'w:gz') as arc:
                    arc.addfile(tarfile.TarInfo('docker-compose.yml'))
                    f = tarfile.TarInfo(entry)
                    if entry.endswith('link'):
                        f.type = tarfile.SYMTYPE
                        f.linkname = '/etc'
                    arc.addfile(f)
                if entry.endswith('occ'):
                    self.assertEqual(t['unpack'](path, Path(tmp), {'_data'}), 1)
                    self.assertFalse((Path(tmp)/'docker-compose.yml').exists())
                else:
                    with self.assertRaises(RuntimeError):
                        t['unpack'](path, Path(tmp), {'_data'})

    def test_commands(self):
        subprocess.run(['sh','-n'],input=t['db_script'].encode(),check=True)
        args = t['command']('70:70',t['pg'],'test',[],['sh'])
        self.assertIn('--rm', args)
        self.assertFalse({'--net-host','--cni','--privileged'}.intersection(args))
        self.assertIn("listen_addresses=''",t['db_script'])
        self.assertEqual(t['diagnostic'](b'private path: permission denied'), ['permission denied'])

    def test_cleanup_on_receive_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            def fail(folder):
                (folder/'marker').touch()
                raise RuntimeError('mock')
            with patch.dict(t['main'].__globals__, prepare=lambda:None, trial=fail,
                            run=lambda *a:b'tmpfs'), patch('os.geteuid',return_value=0), \
                    patch('os.uname') as uname, patch('resource.setrlimit'), patch('os.umask'), \
                    patch.object(Path,'read_text',side_effect=['06ad7c7d67d14b999bf0a196f0142435','header']), \
                    patch('shutil.disk_usage') as usage, patch('tempfile.TemporaryDirectory',
                    return_value=tempfile.TemporaryDirectory(dir=tmp)) as temp:
                uname.return_value.nodename='lab-control-02'
                usage.return_value.free=5000*1024**2
                with self.assertRaisesRegex(RuntimeError,'mock'):
                    t['main']()
                self.assertFalse(Path(temp.return_value.name).exists())


if __name__ == '__main__':
    unittest.main()

import contextlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

here = Path(__file__).resolve().parent
client = runpy.run_path(str(here/'cloud_accept.py'))
trial = runpy.run_path(str(here/'cloud_trial.py'))
target = {'__name__':'test'}
exec(trial['remote_script'](True),target)


class Accept(unittest.TestCase):
    def test_auth_scope(self):
        base = client['issuer']+'/protocol/openid-connect/auth?'
        q = dict(redirect_uri=client['callback'], client_id='nextcloud',state='s',
                 code_challenge_method='S256',code_challenge='test')
        self.assertEqual(client['validate'](base+urlencode(q)),['s'])
        for key, bad in [('redirect_uri','https://example.invalid'),('client_id','other'),
                         ('code_challenge_method','plain'),('state','')]:
            with self.assertRaises(RuntimeError):
                client['validate'](base+urlencode({**q,key:bad}))
        with self.assertRaises(RuntimeError):
            client['validate']('https://example.invalid/?'+urlencode(q))

    def test_pipe_no_auth_output(self):
        header = {'db':[1,'x']}
        body = json.dumps(header).encode()+b'\nEND\n'
        cmd = [sys.executable,'-IB','-c',f'print({body!r}.decode(),end="")']
        receiver = """import sys,json
sys.stdin.buffer.readline()
assert sys.stdin.buffer.read(4)==b'END\\n'
print('LAB_AUTH hidden',flush=True)
assert json.loads(sys.stdin.buffer.readline())['callback']=='private'
print('PASS',flush=True)
"""
        captured = io.StringIO()
        with subprocess.Popen(cmd,stdout=subprocess.PIPE) as sender, \
                patch.dict(client['exchange'].__globals__,authorize=lambda url:{'callback':'private'}), \
                contextlib.redirect_stdout(captured):
            client['exchange']([sys.executable,'-IB','-c',receiver],sender)
        self.assertEqual(captured.getvalue(),'PASS\n')

    def test_mount_limits(self):
        for name in ['datasets','models','..','nas','research-archive/nextcloud-data']:
            with self.assertRaisesRegex(RuntimeError,'scope'):
                with target['nas_subdir'](name, True):
                    self.fail('unexpected mount')

    def test_standalone_web_skips_acceptance(self):
        self.assertNotIn('def nas_probe',trial['remote_script'](False))
        self.assertFalse(target['acceptance'])

    def test_library_cleanup_on_failure(self):
        mounted = []
        @contextlib.contextmanager
        def mount(name):
            mounted.append(name)
            try:
                yield '/run/'+name
            finally:
                self.assertEqual(mounted.pop(),name)
        def fail(tmp, base, mounts, html, pool):
            self.assertEqual(len(pool),24)
            self.assertEqual(mounted,['datasets','models'])
            self.assertEqual(sum(x.endswith('rbind:ro') for x in mounts),2)
            raise RuntimeError('trial aborted')
        with patch.dict(target,acceptance=True,nas_probe=lambda:None,nas_subdir=mount,run_web=fail):
            with self.assertRaisesRegex(RuntimeError,'trial aborted'):
                target['web_trial'](None,None,[],None)
        self.assertEqual(mounted,[])

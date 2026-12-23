"""The workspace helper reads paths and prints one confirmation URL only."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


TOOL = Path(__file__).resolve().parents[1] / 'lab_train.py'
PREFIX = 'https://coder.lab.apple1ab.site/lab/training/new#train='


class TrainingLink(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.project = self.home / '项目 1'
        self.project.mkdir()
        (self.home / '数据').mkdir()
        (self.project / 't.py').write_text("raise RuntimeError('must not run')\n")

    def invoke(self, *args, cwd=None, fail=False):
        res = subprocess.run([sys.executable, '-IB', TOOL, 'train', *args], cwd=cwd or self.project,
                             env=dict(os.environ, HOME=str(self.home)), text=True, capture_output=True)
        if fail:
            self.assertEqual(res.returncode, 2)
            self.assertFalse(res.stdout)
            self.assertNotIn('top-secret-value', res.stderr)
            return
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(res.stdout.startswith(PREFIX))
        encoded = res.stdout.strip()[len(PREFIX):]
        self.assertRegex(encoded, r'^[a-zA-Z0-9_-]+$')
        return json.loads(base64.urlsafe_b64decode(encoded + '==='))

    def test_literal(self):
        args = ['--epochs', '4', '--name', '中文 name', '', '$(touch bad)', '--minutes', '99']
        self.assertEqual(self.invoke('python', './t.py', *args), {
            'project': '项目 1', 'script': 't.py', 'args': args, 'requirements': False,
            'minutes': 60, 'cpu': 1, 'memory_gib': 2,
        })
        self.assertFalse((self.project / 'bad').exists())

    def test_options(self):
        (self.project / 'requirements.txt').write_text('boltons\n')
        spec = self.invoke('--input', '~/数据', '--minutes', '2', '--cpu', '3', '--memory', '8', 'python3', 't.py')
        self.assertEqual((spec['input'], spec['minutes'], spec['cpu'], spec['memory_gib']), ('数据', 2, 3, 8))
        self.assertTrue(spec['requirements'])
        self.assertFalse(self.invoke('--no-requirements', 't.py')['requirements'])

    def test_paths(self):
        self.invoke('t.py', cwd=self.home, fail=True)
        (self.project / 'alias.py').symlink_to('t.py')
        (self.home / 'alias').symlink_to('数据')
        for args in [('alias.py',), ('--input', 'alias', 't.py'), ('--requirements', 't.py'), ('missing.py',),
                     ('../t.py',), ('--input', '/tmp', 't.py'), ('--minutes', '0', 't.py'), ('bash', 't.py')]:
            self.invoke(*args, fail=True)

    def test_arguments(self):
        for arg in ('--token', '--api-key=top-secret-value', 'https://name:top-secret-value@host/',
                    '--access_key', '--password', 'x'*513, '\n'):
            self.invoke('t.py', arg, 'top-secret-value', fail=True)


if __name__ == '__main__':
    unittest.main()

"""Run the reviewed Go payload in a clean directory with no source tree on sys.path."""

import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

RUNTIME = Path(__file__).resolve().parents[3] / 'services/lab-runtime'
sys.path.insert(0, str(RUNTIME / 'internal/training'))
from lab_runner.preparation import prepare

IMPORT = """
import json, sys
before = list(sys.path)
scope = {'__name__': 'review'}
exec(sys.argv[1], scope)
assert sys.path == before
spec = json.loads(sys.argv[2])
digest = scope['prepare'](spec, sys.argv[3], '.')
assert digest == sys.argv[4]
assert scope['train'](spec, digest, './LabRuns/' + sys.argv[3]) == 0
"""


def program():
    return subprocess.check_output(
        ['go', 'run', './cmd/lab-training-review', '--runner'],
        cwd=RUNTIME,
        timeout=90,
        env=dict(os.environ, GOPROXY='off', GOWORK='off', GOTOOLCHAIN='local'),
        text=True,
    )


class EmbeddedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = program()

    def test_identical_across_processes_and_within_argument_budget(self):
        self.assertEqual(self.source, program())
        # Stay comfortably below the Linux/amd64 single argument limit.
        self.assertLess(len(self.source.encode()), 96 * 1024)

    def test_isolated_command_exits_before_touching_expired_plan(self):
        args = base64.b64encode(json.dumps(dict(phase='prepare', spec={}, deadline=0)).encode())
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, '-I', '-B', '-c', self.source, args], cwd=directory, timeout=10
            )
            self.assertEqual(result.returncode, 124)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_bundle_matches_source_and_ignores_local_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'lab_runner.py').write_text("raise AssertionError('untrusted module')")
            project = root / '项目'
            project.mkdir()
            (project / 'train.py').write_text('print("training ok")')
            spec = dict(project=project.name, script='train.py', args=[])
            digest = prepare(spec, str(uuid4()), root)
            task = str(uuid4())
            subprocess.run(
                [sys.executable, '-I', '-B', '-c', IMPORT, self.source, json.dumps(spec), task, digest],
                cwd=root,
                env=dict(os.environ, PYTHONPATH=directory),
                timeout=20,
                check=True,
            )
            self.assertEqual((root / 'LabRuns' / task / 'console.log').read_text(), 'training ok\n')


if __name__ == '__main__':
    unittest.main()

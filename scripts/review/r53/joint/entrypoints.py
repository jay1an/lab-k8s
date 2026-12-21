"""Run from a candidate root with R53_PYTHON and terraform on PATH."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import uuid

ROOT = Path('deploy/workspace-images/student-env').resolve()


class EntryPoints(unittest.TestCase):
    def test_template(self):
        subprocess.run(['terraform', 'fmt', '-check', '-no-color',
                        ROOT / 'integration/template-env.tf'], check=True)

    def test_wrong_interpreter(self):
        with tempfile.TemporaryDirectory() as home:
            env = dict(HOME=home, PATH='/usr/bin:/bin', LAB_ENV_WORKSPACE_ID=str(uuid.uuid4()),
                       LAB_ENV_IMAGE_DIGEST='sha256:'+'a'*64, PIP_NO_INDEX='1',
                       PIP_DISABLE_PIP_VERSION_CHECK='1')
            base = os.environ['R53_PYTHON']
            def invoke(*args):
                return subprocess.check_output(args, env=env, text=True, timeout=90)
            ensure = [base, ROOT / 'student_env.py', 'ensure']
            invoke(*ensure)
            current = next(Path(home).glob('.lab-env/workspaces/*/*/current'))
            self.assertTrue(current.resolve().is_relative_to(home))
            pip = current / 'bin/pip'
            pip.rename(pip.with_suffix('.saved'))
            import shlex
            pip.write_text('#!/bin/sh\nexec ' + shlex.quote(base) + ' -m pip "$@"\n')
            pip.chmod(0o755)
            self.assertTrue(pip.is_file())
            expected = invoke(current / 'bin/python', '-m', 'pip', '--version')
            self.assertNotEqual(invoke(pip, '--version'), expected)
            invoke(*ensure)
            self.assertEqual(invoke(pip, '--version'), expected)

    def test_no_host(self):
        with tempfile.TemporaryDirectory() as home:
            env = dict(HOME=home, PATH='/usr/bin:/bin', LAB_ENV_WORKSPACE_ID=str(uuid.uuid4()),
                       LAB_ENV_IMAGE_DIGEST='sha256:'+'a'*64, LAB_PYPI_URL='https:///simple/')
            result = subprocess.run([os.environ['R53_PYTHON'], ROOT / 'student_env.py', 'shell'],
                                    env=env, capture_output=True, timeout=20)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(b'PIP_INDEX_URL=', result.stdout)


if __name__ == '__main__':
    unittest.main()

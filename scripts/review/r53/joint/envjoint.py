"""From a joint candidate root, run python3 envjoint.py Joint.test_joint."""
import os
import pathlib
import subprocess
import sys
import unittest
import uuid

base = pathlib.Path.cwd() / 'deploy/workspace-images/student-env'
sys.path.insert(0, 'deploy/workspace-egress/python-index/tests')
import test_python_index as pi


class Joint(pi.EndToEndTests):
    def test_joint(self):
        up = self.start_upstream()
        try:
            _, port = self.start_service(up.port)
            env = dict(HOME=str(self.dir), LAB_ENV_WORKSPACE_ID=str(uuid.uuid4()),
                       LAB_ENV_IMAGE_DIGEST='sha256:'+'d'*64,
                       LAB_PYPI_URL=f'https://localhost:{port}/simple/',
                       PIP_CERT=str(self.ca), NO_PROXY='localhost',
                       PIP_DISABLE_PIP_VERSION_CHECK='1',
                       PATH=str(pathlib.Path(self.python).parent)+':/usr/bin:/bin')

            def run(cmd):
                return subprocess.run(['/bin/sh', '-ec', cmd], env=env, text=True,
                                      capture_output=True, timeout=50)

            fragment = (base/'integration/startup-fragment.sh').read_text().replace(
                '/opt/lab-student-env', str(base))
            profile = '. "$HOME/.profile"; '
            probe = 'python -c "import demo_pkg,demo_dep"'
            with self.subTest('startup'):
                result = run(fragment+'\ntest -n "$VIRTUAL_ENV" && test -n "$JUPYTER_PATH"')
                self.assertEqual(result.returncode, 0, result.stderr)
            install = run(profile+'pip install demo-pkg==1.0.0; '+probe)
            self.assertEqual(install.returncode, 0, install.stderr)
            reopen = run(fragment+'\n'+profile+probe)
            self.assertEqual(reopen.returncode, 0, reopen.stderr)
            remove = run(profile+'test -n "$VIRTUAL_ENV"; case "$VIRTUAL_ENV" in "$HOME"/*) ;; *) exit 2;; esac; mv "$VIRTUAL_ENV/bin/pip" "$VIRTUAL_ENV/bin/pip.old"')
            self.assertEqual(remove.returncode, 0)
            result = run(fragment+'\n'+profile+'test "$(command -v pip)" = "$VIRTUAL_ENV/bin/pip"; '+probe)
            self.assertEqual(result.returncode, 0, 'damaged pip not repaired or packages lost')
        finally:
            up.stop()


if __name__ == '__main__':
    unittest.main()

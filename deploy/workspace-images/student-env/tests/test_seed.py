"""Check seed selection, isolation and retry behavior without a package server."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import student_env as env


class SeedTests(unittest.TestCase):
    def setUp(self):
        self.workdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.workdir.cleanup)
        home = Path(self.workdir.name)
        self.venv = env.StudentEnvironment(home, '00000000-0000-4000-8000-000000000001',
                                          sorted(env.PINNED_BASES)[0])
        self.venv.abi = 'cpython3.13'
        self.wheel = home/'pip.whl'
        self.wheel.touch()
        self.ok = subprocess.CompletedProcess([], 0, '', '')
        patcher = patch.object(env, 'PIP_WHEEL', self.wheel)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_only_verified_images_and_abi_get_offline_seed(self):
        digest = self.venv.image_digest
        for image, abi, present in [(digest, 'cpython3.11', True), ('sha256:'+'1'*64, 'cpython3.13', True),
                                     (digest, 'cpython3.13', False)]:
            self.venv.image_digest = image
            self.venv.abi = abi
            if not present:
                self.wheel.unlink()
            with patch.object(subprocess, 'run', return_value=self.ok) as run:
                self.venv._create_venv(self.venv.path)
                run.assert_called_once()
                self.assertNotIn('--without-pip', run.call_args.args[0])

    def test_new_pip_lives_inside_workspace(self):
        with patch.dict(os.environ, {'PIP_TARGET':'/tmp/unused','PIP_EXTRA_INDEX_URL':'unused'}), \
             patch.object(subprocess, 'run', return_value=self.ok) as run:
            self.venv._create_venv(self.venv.path)
        make, install = run.call_args_list
        self.assertIn('--without-pip', make.args[0])
        cmd = install.args[0]
        self.assertEqual(cmd[0], str(self.venv.path/'bin/python'))
        self.assertEqual(cmd[-2:], [str(self.venv.path),str(self.wheel)])
        script = cmd[cmd.index('-c')+1]
        self.assertIn('--no-compile', script)
        self.assertIn('--no-index', script)
        self.assertEqual({k:v for k,v in install.kwargs['env'].items() if k.startswith('PIP_')},
                         {'PIP_CONFIG_FILE':os.devnull})

    def test_failed_wheel_does_not_select_system_pip(self):
        failed = subprocess.CompletedProcess([], 1, '', 'no space')
        with patch.object(subprocess, 'run', side_effect=[self.ok,failed]) as run:
            with self.assertRaisesRegex(env.EnvironmentError,'offline pip installation failed'):
                self.venv._create_venv(self.venv.path)
            self.assertEqual(run.call_count,2)

    def test_one_module_check_and_both_console_checks(self):
        for name in ('pip','pip3'):
            path = self.venv.path/'bin'/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.touch(mode=0o700)
        version = subprocess.CompletedProcess([], 0, 'pip 25.1.1 from '+str(self.venv.path), '')
        with patch.object(subprocess, 'run', return_value=version) as run:
            self.venv._ensure_pip(self.venv.path)
        self.assertEqual([Path(c.args[0][0]).name for c in run.call_args_list], ['python','pip','pip3'])

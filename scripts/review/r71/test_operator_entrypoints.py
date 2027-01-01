"""Operator help must work from a new checkout with no private configuration."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

OPS = Path(__file__).resolve().parents[2] / 'operations'
sys.path.insert(0, str(OPS))
from r71 import rollout_tools


# A blocked call is still an error if the module catches the exception.
ISOLATED = """
import os, runpy, sys
actions = []
def observe(event, args):
    if event == 'open':
        path, mode, flags = args
        if flags & (os.O_RDWR | os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            event = 'write'
        elif (isinstance(path, str) and os.path.abspath(path).startswith(PRIVATE)
              and not os.path.abspath(path).startswith(sys.prefix + os.sep)):
            event = 'operator state'
        else:
            return
    elif event == 'socket.bind' and args[1] == ('::1', 0):
        # urllib3 probes loopback IPv6 support on import without connecting.
        return
    elif event not in (
        'subprocess.Popen', 'socket.connect', 'socket.getaddrinfo', 'socket.bind',
        'os.system', 'os.mkdir', 'os.remove', 'os.rename', 'os.chmod', 'os.rmdir', 'os.symlink',
    ):
        return
    actions.append(event)
    raise RuntimeError('unexpected operation ' + event)

# A local test virtualenv can also live under the ignored target/ tree.
PRIVATE = sys.argv[1] + os.sep
sys.argv = sys.argv[2:]
sys.addaudithook(observe)
try:
    runpy.run_path(sys.argv[0], run_name='__main__')
finally:
    if actions:
        raise RuntimeError('unexpected operations ' + repr(actions))
"""


class OperatorHelp(unittest.TestCase):
    def execute(self, script, argument='--help', expected=0):
        with TemporaryDirectory() as home:
            result = subprocess.run(
                [sys.executable, '-IB', '-c', ISOLATED, OPS.parents[1] / 'target', script, argument],
                cwd=home, env={'HOME': home, 'PATH': '', 'KUBECONFIG': os.devnull, 'LC_ALL': 'C.UTF-8'},
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, expected, result.stderr[-800:])
            self.assertIn('usage:', result.stdout if expected == 0 else result.stderr)

    def test_offline_help(self):
        scripts = (
            'build_history', 'release_history',
            'cloud_logout', 'cloud_release', 'coder_read_renew', 'dav_artifact', 'home_daily', 'labctl',
            'operator_site', 'paper_export', 'paper_receiver', 'paper_recovery', 'portal_build', 'reader_release', 'release_cache',
            'workspace_templates', 'r58/build', 'release_plan', 'r71/archive_images', 'r71/backend', 'r71/catalog_release',
            'r71/cloud_picker', 'r71/portal', 'r71/workspaces', 'r72/telemetry', 'r73/exchange_cloud',
            'r73/restore_lab_dns', 'r73/status_templates', 'r74/academic', 'r74/dav_burst',
            'r74/workspace_web', 'r75/dav_students', 'r75/schedule', 'r75/traffic', 'r76/cloud_app',
            'r76/personal_dav', 'r76/retire_history', 'r76/views', 'r77/directory', 'r79/account_templates',
            'r79/consumer', 'r79/renew_dav', 'r79/worker',
        )
        for name in scripts:
            with self.subTest(name=name):
                self.execute(OPS / (name + '.py'))

    def test_rebuild_help_does_not_start_a_build(self):
        self.execute(OPS.parent / 'review' / 'service_builds.py')

    def test_invalid_actions_are_rejected_before_opening_a_lock(self):
        for name in ('build_history', 'release_history', 'r58/build', 'r71/backend', 'r71/workspaces', 'r73/exchange_cloud', 'r77/directory'):
            with self.subTest(name=name):
                self.execute(OPS / (name + '.py'), 'invalid-action', 2)


class OperatorScope(unittest.TestCase):
    def tearDown(self):
        rollout_tools.services.cache_clear()

    def test_wrong_cluster_refused_before_reading_bindings(self):
        with (patch.object(rollout_tools, 'k', return_value='unknown'),
              patch.object(rollout_tools, '_load') as load, self.assertRaisesRegex(RuntimeError, 'context')):
            rollout_tools.services()
        load.assert_not_called()

    def test_bindings_still_match_the_read_only_check(self):
        with (patch.object(rollout_tools, 'k', return_value=rollout_tools.context),
              patch.object(rollout_tools, '_load', return_value=SimpleNamespace(members=['other'])),
              self.assertRaisesRegex(RuntimeError, 'bindings')):
            rollout_tools.services()

    def test_failed_load_preserves_import_paths(self):
        original = sys.path[:]

        def missing(_):
            sys.path.insert(0, '/unrelated')
            raise ImportError

        with patch.object(rollout_tools, 'import_module', side_effect=missing), self.assertRaises(ImportError):
            rollout_tools._load('services')
        self.assertEqual(sys.path, original)

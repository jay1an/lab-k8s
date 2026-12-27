"""Development checks must work without operator settings or a live API."""

from pathlib import Path
from types import SimpleNamespace
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local import isolated, toolchain


def select(*groups, browser=False, nextcloud=False):
    return toolchain.Plan.select(groups, SimpleNamespace(browser=browser, nextcloud=nextcloud))


class Toolchain(unittest.TestCase):
    def test_basic_setup_does_not_require_other_stacks(self):
        with patch.object(toolchain.subprocess, 'run', side_effect=AssertionError):
            select('docs').check({'PATH': ''})
            with self.assertRaisesRegex(RuntimeError, 'openssl'):
                select('ops').check({'PATH': ''})
        self.assertEqual(select('docs', 'ops').packages, ())
        self.assertFalse(select('portal').modules)
        self.assertFalse(select('cloud').modules)
        self.assertEqual(select('cloud', nextcloud=True).modules, (toolchain.DAV,))
        self.assertEqual(select('accounts', nextcloud=True).modules, select('accounts').modules)
        self.assertEqual(select('resources').modules, ('services/resource-accounting', 'services/lab-resources'))
        self.assertNotIn('services/resource-accounting', select('accounts').modules)
        self.assertEqual(
            select('student').modules,
            ('services/training-hardware', 'services/resource-accounting', 'services/lab-policy', 'services/lab-runtime'),
        )
        self.assertEqual(
            select('policy', 'http').modules,
            ('services/training-hardware', 'services/resource-accounting', 'services/lab-policy', 'services/lab-resources'),
        )

    def test_browser_is_intrinsic_for_real_logins_and_roles(self):
        for group in ('accounts', 'paper-roles'):
            self.assertEqual(select(group).packages, (toolchain.BROWSER,))
        self.assertEqual(select('portal').packages, (toolchain.WEB,))
        self.assertEqual(select('cloud', nextcloud=True).packages, ())
        self.assertEqual(
            select('http', 'accounts', browser=True).packages, (toolchain.WEB, toolchain.BROWSER)
        )

    def test_tool_probes_name_the_unavailable_component(self):
        with patch.object(toolchain, 'require'), patch.object(toolchain, 'run', return_value='v22.11.0'):
            with self.assertRaisesRegex(RuntimeError, 'Node.js'):
                select('portal').check({})
        with patch.object(toolchain, 'require'), patch.object(toolchain, 'run', return_value='curl\nzip'):
            with self.assertRaisesRegex(RuntimeError, 'pdo_sqlite'):
                select('paper-roles').check({'LAB_TEST_PHP': '/local/php'})
        with patch.object(toolchain, 'require'), patch.object(toolchain, 'run', return_value='v22.12.0'):
            with patch.object(toolchain.os, 'access', return_value=False):
                with self.assertRaisesRegex(RuntimeError, 'npm ci --prefix web/lab-portal'):
                    select('portal').check({})

    def test_fresh_home_preserves_selected_offline_caches_only(self):
        with tempfile.TemporaryDirectory() as work:
            private = Path(work) / 'operator'
            private.mkdir()
            (private / '.npmrc').write_text('unused')
            source = dict(
                HOME=str(private),
                PATH='/bin',
                GOCACHE='/compile',
                GOMODCACHE='/modules',
                npm_config_cache='/offline',
                KUBECONFIG='/unrelated',
                LAB_POLICY_DATABASE_URL='unused',
                SSH_AUTH_SOCK='/unrelated',
                AWS_PROFILE='unused',
                HTTPS_PROXY='unused',
            )
            with patch.dict(os.environ, source, clear=True):
                env = isolated.review_environment(work)
            self.assertNotEqual(env['HOME'], source['HOME'])
            self.assertFalse((Path(env['HOME']) / '.npmrc').exists())
            self.assertIn('contexts: []', Path(env['KUBECONFIG']).read_text())
            self.assertEqual(env['GOPROXY'], 'off')
            for name in ('GOCACHE', 'GOMODCACHE', 'npm_config_cache'):
                self.assertEqual(env[name], source[name])
            for name in ('LAB_POLICY_DATABASE_URL', 'SSH_AUTH_SOCK', 'AWS_PROFILE', 'HTTPS_PROXY'):
                self.assertNotIn(name, env)

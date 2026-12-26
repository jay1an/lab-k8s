"""Verify that first-time setup stays small and failures point to one manifest."""
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

REVIEW = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REVIEW))
from local import prerequisites


class Requirements(unittest.TestCase):
    @staticmethod
    def names(filename):
        lines = (REVIEW / filename).read_text().splitlines()
        return {match[1] for line in lines if (match := re.match(r'^([\w-]+)>=', line))}

    def test_declared_packages_cover_the_actual_checks(self):
        minimal = self.names('requirements-ops.txt')
        self.assertEqual(minimal, set(prerequisites.OPS.values()))
        self.assertIn('-r requirements-ops.txt', (REVIEW / 'requirements.txt').read_text().splitlines())
        required = {name for group in prerequisites.PACKAGES.values() for name in group.values()}
        self.assertEqual(required, minimal | self.names('requirements.txt'))

    def test_small_checks_do_not_need_the_optional_environment(self):
        with patch.object(prerequisites, 'import_module', side_effect=ImportError) as load:
            prerequisites.python_packages(['docs', 'cloud', 'portal'])
            load.assert_not_called()
            with self.assertRaisesRegex(SystemExit, 'requirements-ops.txt') as error:
                prerequisites.python_packages(['ops'])
            for name in prerequisites.OPS.values():
                self.assertIn(name, str(error.exception))
            with self.assertRaisesRegex(SystemExit, 'requirements.txt'):
                prerequisites.python_packages(['ops', 'http'])
            with self.assertRaisesRegex(SystemExit, 'cryptography'):
                prerequisites.python_packages(['cloud'], nextcloud=True)

    def test_missing_login_tools_fail_before_any_services_start(self):
        with patch.dict('os.environ', LAB_TEST_KEYCLOAK=str(REVIEW)):
            with self.assertRaisesRegex(SystemExit, 'LAB_TEST_KEYCLOAK'):
                prerequisites.account_tools()

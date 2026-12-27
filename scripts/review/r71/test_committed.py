"""Offline handover checks should be reproducible with no existing target directory."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local import browser_env, committed
from local.toolchain import Plan


class HandoverTests(unittest.TestCase):
    def test_documentation_only_needs_no_database_browser_or_cloud(self):
        options = SimpleNamespace(nextcloud=False, browser=False)
        with patch.dict(os.environ, LAB_TEST_NEXTCLOUD='/missing', LAB_TEST_CJK_FONT='/absent'):
            plan = Plan.select({'docs'}, options)
            self.assertEqual(plan.paths({}), {})

    def test_just_screenshots_and_logs_survive_the_temporary_tree(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            output = root / 'out'
            output.mkdir()
            report = root / 'target/local-check-abc'
            report.mkdir(parents=True)
            for name in ('view.png', 'test.log', 'browser.json', 'state.db'):
                (report / name).write_bytes(b'fixture')
            (report / 'alias.log').symlink_to(report / 'test.log')
            (root / 'target/lab-cross-link').symlink_to(report, target_is_directory=True)
            (root / 'target/unrelated.log').write_bytes(b'ignore')
            committed.retain_results(root, output)
            self.assertEqual(
                sorted(p.relative_to(output).as_posix() for p in output.rglob('*') if p.is_file()),
                ['local-check-abc/test.log', 'local-check-abc/view.png'],
            )

    def test_receipt_only_marks_pass_after_successful_exit(self):
        with (
            tempfile.TemporaryDirectory() as work,
            patch.object(committed, 'ROOT', Path(work)),
            redirect_stdout(StringIO()),
        ):
            with committed.evidence('b' * 40, ('docs', 'ops'), ['--race'], preflight=False) as folder:
                summary = folder / 'summary.json'
                self.assertEqual(json.loads(summary.read_text())['status'], 'incomplete')
            values = json.loads(summary.read_text())
            self.assertEqual(values['status'], 'passed')
            self.assertEqual(values['groups'], ['docs', 'ops'])
            self.assertEqual(values['flags'], ['--race'])
            self.assertEqual(values['revision'], 'b' * 40)
            self.assertGreaterEqual(values['duration_seconds'], 0)
            self.assertEqual(list(folder.iterdir()), [summary])

    def test_cancellation_and_failure_never_pass_or_include_sensitive_messages(self):
        for exception, status in (
            (SystemExit(7), 'failed'),
            (OSError('private path'), 'failed'),
            (KeyboardInterrupt(), 'interrupted'),
        ):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as work:
                with patch.object(committed, 'ROOT', Path(work)), redirect_stdout(StringIO()):
                    with self.assertRaises(type(exception)):
                        with committed.evidence('c' * 40, ['ops'], [], preflight=False) as folder:
                            raise exception
                    result = (folder / 'summary.json').read_text()
                    self.assertNotIn('private path', result)
                    self.assertNotIn(work, result)
                    self.assertEqual(json.loads(result)['status'], status)

    def test_preflight_creates_no_check_record(self):
        with tempfile.TemporaryDirectory() as work, patch.object(committed, 'ROOT', Path(work)):
            with committed.evidence('d' * 40, ['docs'], [], preflight=True) as folder:
                self.assertIsNone(folder)
            self.assertFalse((Path(work) / 'target').exists())

    def test_local_font_and_cache_disappear_after_browser_exit(self):
        with tempfile.TemporaryDirectory() as work:
            font = Path(work) / 'Test Font.ttf'
            font.write_bytes(b'fixture')
            with patch.dict(os.environ, LAB_TEST_CJK_FONT=str(font)):
                with browser_env.browser_environment({}) as env:
                    config = Path(env['FONTCONFIG_FILE'])
                    self.assertEqual(env['LAB_BROWSER_CJK'], '1')
                    folder = Path(ElementTree.parse(config).findtext('dir'))
                    self.assertEqual((folder / font.name).resolve(), font)
                self.assertFalse(config.exists())
                self.assertTrue(font.exists())

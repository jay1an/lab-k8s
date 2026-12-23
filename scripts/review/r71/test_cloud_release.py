"""No kubectl, browser, Git history or live service is used by these checks."""
import base64
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations/r71'))
import cloud_picker as release

PAPERS = release.CHANGES['papers']
PICKER = release.CHANGES['picker']


class CloudUpdate(unittest.TestCase):
    def test_payload_only_contains_paper_css_and_js(self):
        self.assertEqual(PAPERS.before, PICKER.after)
        self.assertEqual(PAPERS.paths, {'css/r46/workspace.css', 'js/r46/workspace.js'})

        def tree(ref, prefix):
            if ref == release.cloud.baseline:
                return {key: b'compat' for key in release.cloud.legacy_static}
            if prefix.endswith('lab_papers'):
                return {path: ref.encode() for path in PAPERS.paths}
            return {'existing': b'version'}

        with patch.object(release.cloud, 'tree', tree):
            plan = json.loads(release.plan(PAPERS))
        self.assertEqual(plan['lab_papers'][2].keys(), PAPERS.paths)
        for companion in ('portal_link', 'lab_library'):
            before, after, changed = plan[companion]
            self.assertEqual(before, after)
            self.assertFalse(changed)
        self.assertTrue(release.cloud.legacy_static <= plan['lab_library'][1].keys())

    def test_plan_rejects_drift_in_companion_app(self):
        def tree(ref, prefix):
            if ref == release.cloud.baseline:
                return {key: b'old' for key in release.cloud.legacy_static}
            if prefix.endswith('lab_papers'):
                return {path: ref.encode() for path in PAPERS.paths}
            return {'unexpected': ref.encode()}

        with patch.object(release.cloud, 'tree', tree):
            with self.assertRaisesRegex(RuntimeError, 'unexpected delta'):
                release.plan(PAPERS)

    def exercise(self, *, preview_fails=False):
        events = []
        prefix = release.root / release.cloud.apps[PAPERS.app][0]
        assets = {p: base64.b64encode((prefix / p).read_bytes()).decode() for p in PAPERS.paths}

        def dialog(preview=False):
            events.append('preview' if preview else 'browser')
            if preview == preview_fails:
                raise RuntimeError('dialog failed')

        def apply(phase, payload, revision):
            self.assertEqual(revision, PAPERS.after)
            events.append(phase)

        with (
            patch.object(release.subprocess, 'check_output', return_value=release.cloud.ctx),
            patch.object(release, 'plan', return_value=json.dumps({PAPERS.app: [{}, {}, assets]})),
            patch.object(release.cloud, 'current', return_value='unchanged-pod'),
            patch.object(release.cloud, 'inventory'),
            patch.object(release.cloud, 'apply', apply),
            patch.object(release, 'check_roles'),
            patch.object(release, 'check_dialog', dialog),
            self.assertRaisesRegex(RuntimeError, 'dialog failed'),
        ):
            release.main('release', PAPERS)
        return events

    def test_preview_failure_does_not_switch(self):
        self.assertEqual(self.exercise(preview_fails=True), ['preview'])

    def test_failed_browser_after_switch_restores(self):
        self.assertEqual(self.exercise(), ['preview', 'stage', 'switch', 'verify', 'browser', 'restore', 'inspect'])

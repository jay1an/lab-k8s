"""The workspace template has exactly one trusted source for personal disk access."""

from pathlib import Path
import json
import sys
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations' / 'r79'))
import student_template as tpl


class WorkspaceTemplates(unittest.TestCase):
    def setUp(self):
        self.pilots = [str(uuid.uuid4()) for _ in range(3)]
        self.guard = 'contains(' + json.dumps(self.pilots) + ', data.coder_workspace_owner.current.id)'
        self.cli = '            if [ "${' + self.guard + '}" = "true" ]; then'
        self.old = '\n'.join(
            [
                'program = [' + self.guard + ' ? "' + tpl.HELPER + '" : var.lab_policy_helper]',
                'exchange_expected = var.enable_exchange && '
                + self.guard
                + ' && local.gate_enabled && !local.template_preview',
                'exchange_ready = ' + tpl.READY,
                'exchange_enabled = local.exchange_expected && local.exchange_ready',
                tpl.HOME,
                '              ensure-environment',
                '            fi',
                self.cli,
                '              mkdir -m 700 /tmp/lab-student-env/bin',
                '              install-lab',
                '            fi',
                'local.exchange_enabled ? [1] : []',
            ]
        )

    def test_replaces_legacy_list_only(self):
        new = tpl.render(self.old, self.pilots)
        self.assertNotIn('contains(', new)
        self.assertIn('program = ["' + tpl.HELPER + '"]', new)
        self.assertIn(tpl.EXCHANGE, new)
        self.assertIn(tpl.READY, new)
        self.assertIn('exchange_enabled = local.exchange_expected && local.exchange_ready', new)
        self.assertIn('local.exchange_enabled ? [1] : []', new)
        self.assertEqual(new.count(tpl.HOME), 2)
        self.assertTrue(new.endswith('local.exchange_enabled ? [1] : []'))

    def test_unrecognized_scope_or_missing_server_confirmation_rejected(self):
        missing = self.old.replace('local.exchange_expected && local.exchange_ready', 'true')
        for invalid in (
            self.old.replace(self.pilots[0], str(uuid.uuid4()), 1),
            self.old + '\n' + self.cli,
            missing,
            self.old.replace(tpl.HELPER, 'unknown'),
            self.old.replace(tpl.READY, 'true'),
        ):
            with self.assertRaises(ValueError):
                tpl.render(invalid, self.pilots)

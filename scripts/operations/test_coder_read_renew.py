"""Simulate the clock, reader change, interrupted rollout and operator races."""

import base64
from contextlib import ExitStack, nullcontext
from datetime import timedelta
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coder_read_renew as renew


class TestRenew(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.directory = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.pending = self.directory / 'pending'
        self.clock = renew.now()
        self.site = SimpleNamespace(owner_file=Path('not-accessed'))
        self.active = 'old'
        self.version = 'one'
        self.hours = 47
        self.restarts = 0
        self.lost = False
        self.session = Mock(owner='owner')
        self.writer = Mock(return_value='newtoken01-new')
        self.log = Mock()
        self.verify = Mock(return_value={})
        stack.enter_context(
            patch.multiple(
                renew,
                STATE=self.directory,
                kube=self.kube,
                issue=self.writer,
                owner_session=Mock(return_value=nullcontext(self.session)),
                now=lambda: self.clock,
                record=self.log,
            )
        )
        stack.enter_context(
            patch.multiple(
                renew.coder_reader,
                metadata=self.metadata,
                fetch=self.verify,
                inspect=lambda *a: self.clock + timedelta(days=7),
            )
        )

    def metadata(self, *args):
        return self.clock + timedelta(hours=self.hours), self.active

    def kube(self, *args, data=None):
        if 'get' in args:
            return json.dumps(
                dict(
                    metadata=dict(resourceVersion=self.version),
                    data=dict(token=base64.b64encode(self.active.encode()).decode()),
                )
            )
        if 'patch' in args:
            self.assertIn('--patch-file=/dev/stdin', args)
            test, update = json.loads(data)
            self.assertEqual(test, dict(op='test', path='/metadata/resourceVersion', value='one'))
            self.assertEqual((update['op'], update['path']), ('replace', '/data/token'))
            if self.version != test['value']:
                raise RuntimeError('concurrent change')
            self.active = base64.b64decode(update['value']).decode()
            self.hours = 168
            if self.lost:
                raise TimeoutError()
        elif 'restart' in args:
            self.restarts += 1
        else:
            self.assertIn('status', args)

    def test_threshold(self):
        for seconds, expected in [(172801, False), (172800, True), (1, True), (-1, True)]:
            self.assertEqual(renew.due(self.clock + timedelta(seconds=seconds), self.clock), expected)

    def test_inactive_until_due_and_dry_run_never_changes_receipt(self):
        self.hours = 120
        renew.run(self.site, True)
        self.log.assert_called_once()
        self.hours = 47
        renew.run(self.site, False)
        self.log.assert_called_once()
        self.writer.assert_not_called()
        self.assertFalse(self.pending.exists())
        self.assertEqual(self.restarts, 0)

    def test_expired_reader(self):
        self.hours = -1
        renew.run(self.site, True)
        self.writer.assert_called_once()
        self.assertEqual((self.active, self.restarts), ('newtoken01-new', 1))
        self.assertEqual(self.verify.call_args.args[-1], 'newtoken01-new')
        self.assertFalse(self.pending.exists())

    def test_lost_patch_response_recovers_without_second_issue(self):
        self.lost = True
        with self.assertRaises(TimeoutError):
            renew.run(self.site, True)
        self.assertTrue(self.pending.exists())
        self.assertEqual((self.active, self.restarts), ('newtoken01-new', 0))
        self.session.call.assert_not_called()
        renew.run(self.site, True)
        self.writer.assert_called_once()
        self.assertEqual(self.restarts, 1)
        self.assertFalse(self.pending.exists())

    def test_concurrent_update_wins(self):
        def intervene(_):
            self.active, self.version, self.hours = 'other', 'two', 120
            return 'newtoken01-new'

        self.writer.side_effect = intervene
        with self.assertRaisesRegex(RuntimeError, 'concurrent change'):
            renew.run(self.site, True)
        self.assertEqual((self.active, self.restarts), ('other', 0))
        self.session.call.assert_called_once_with('DELETE', 'users/owner/keys/newtoken01', expected=(204,))
        renew.run(self.site, True)
        self.writer.assert_called_once()
        self.assertEqual((self.active, self.restarts), ('other', 1))

    def test_check_failure_leaves_pending_until_verified(self):
        self.verify.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            renew.run(self.site, True)
        self.assertTrue(self.pending.exists())
        self.log.assert_not_called()
        self.verify.side_effect = None
        renew.run(self.site, True)
        self.writer.assert_called_once()
        self.assertFalse(self.pending.exists())


if __name__ == '__main__':
    unittest.main()

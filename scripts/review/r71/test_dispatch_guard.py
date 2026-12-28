"""The publisher may pause *starts* only for a cooperating Runtime switch."""

from contextlib import nullcontext
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from r71 import dispatch_guard as guard
from r71.versions import MAINTENANCE_PATHS, STATES


def session(script):
    return guard.hold([sys.executable, '-IBu', '-c', script])


class DispatchGuard(unittest.TestCase):
    def test_only_supported_runtime_switches_take_the_key(self):
        with patch.object(guard, 'hold', return_value=nullcontext()) as hold:
            # Cover every Policy change, including rollback, and every web
            # switch without maintaining a second list of releases.
            for previous, current, disabled in MAINTENANCE_PATHS:
                edges = [(current, disabled)]
                if STATES[previous].controller == STATES[current].controller:
                    edges.append((previous, current))
                for left, right in edges:
                    with self.subTest(left=left, right=right):
                        for start, end in ((left, right), (right, left)):
                            with guard.for_switch(STATES[start], STATES[end]) as ping:
                                ping()
                        hold.assert_not_called()
            # Both sides of this older Runtime transition predate the guard.
            with guard.for_switch(STATES['r130'], STATES['r138']) as ping:
                ping()
            hold.assert_not_called()
            for left, right in [('r181', 'r182'), ('r182', 'r181')]:
                with guard.for_switch(STATES[left], STATES[right]):
                    pass
                command, = hold.call_args.args
                self.assertEqual(command[:3], ['kubectl', '--context', 'kubernetes-admin@lab-gpu-cloud'])
                self.assertIn('-i', command)
                self.assertIn('-qXAt', command)
                self.assertNotIn('-c', command)
            self.assertEqual(hold.call_count, 2)
            with self.assertRaises(ValueError):
                guard.for_switch(STATES['r139'], STATES['r182'])

    def test_disconnect_or_contention_stops_before_mutation(self):
        for answer in ('', 't', 'f\n', 'notice\n'):
            with self.subTest(answer=answer), self.assertRaises(RuntimeError):
                with session(f'import sys; input(); sys.stdout.write({answer!r})'):
                    self.fail('unconfirmed session allowed a switch')

    def test_session_must_survive_until_and_through_rollback(self):
        for replies in (1, 2):
            script = f'for _ in range({replies}): input(); print("t")'
            with self.subTest(replies=replies), self.assertRaises(RuntimeError):
                with session(script) as ping:
                    ping()

    def test_split_confirmations_and_explicit_release(self):
        with session("""
import sys
import time
for expect in ['pg_try_advisory_lock', 'SELECT true', 'pg_advisory_unlock']:
    assert expect in input()
    sys.stdout.write('t')
    time.sleep(0.01)
    sys.stdout.write('\\n')
""") as ping:
            ping()

    def test_keep_original_release_error(self):
        with self.assertRaisesRegex(ValueError, 'failed smoke test'):
            with session('input(); print("t")'):
                raise ValueError('failed smoke test')

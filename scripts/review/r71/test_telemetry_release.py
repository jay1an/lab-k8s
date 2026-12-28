"""Exercise fleet and reader deployment boundaries without running kubectl."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from r72 import telemetry as tel

FLEET = ('compute-a', 'compute-b', 'new-node')


class TelemetryScope(unittest.TestCase):
    def targets(self, *args):
        with (
            patch.object(tel, 'NODES', dict.fromkeys(FLEET)),
            patch.object(tel, 'k', return_value=tel.context),
            patch.object(tel, 'change') as change,
        ):
            tel.run(*args)
        calls = [entry.args for entry in change.call_args_list]
        self.assertTrue(calls)
        self.assertTrue(all(action == args[0] and seen is calls[0][2] for _, action, seen in calls))
        return tuple(name for name, _, _ in calls)

    def test_maintenance_scopes_do_not_overlap(self):
        for action in ('check', 'stage', 'release', 'check-restore', 'restore'):
            with self.subTest(action=action):
                self.assertEqual(self.targets(action), (tel.READER_NODE,))
                self.assertEqual(self.targets(action, 'collectors'), FLEET)

    def test_verification_checks_all_devices_and_reader(self):
        for component in ('reader', 'collectors'):
            self.assertEqual(self.targets('verify', component), (*FLEET, tel.READER_NODE))

    def test_reader_rollback_reuses_current_config_and_checks_budget(self):
        before = {
            'metadata': {'annotations': {tel.KEY: tel.READER}},
            'spec': {
                'containers': [
                    {'name': tel.RESOURCES, 'image': 'localhost/lab-resources@sha256:' + '0' * 64}
                ],
                'initContainers': [{'image': tel.SHELL_CONTROL}],
                'nodeSelector': {'kubernetes.io/hostname': tel.READER_NODE},
            },
        }
        with (
            patch.object(tel, 'current', return_value=before),
            patch.object(tel, 'k', side_effect=AssertionError('unexpected cluster call')),
            patch.object(tel, 'build') as build,
            patch.object(tel, 'Release') as release,
            patch('release_inventory.check_growth') as growth,
            patch.object(tel, 'deploy') as deploy,
        ):
            pack = release.return_value
            pack.template.return_value = before
            pack.parts = [b'part']
            pack.app = pack.ns = tel.RESOURCES
            pack.key = tel.RESOURCES + '-0123456789abcd'
            tel.change(tel.READER_NODE, 'check-restore', set())
            build.program.assert_called_once_with(
                tel.RESOURCES, tel.PREVIOUS_READER_SOURCE, tel.PREVIOUS_READER, collector=False
            )
            self.assertIs(release.call_args.args[2], build.program.return_value)
            self.assertEqual(release.call_args.args[-1], tel.PREVIOUS_READER)
            pack.template.assert_called_once_with(before)
            growth.assert_called_once_with(tel.k, pack.key, 1)
            pack.install.assert_called_once_with(dry=True)
            self.assertEqual(deploy.call_args.kwargs, {'dry': True})
            pack.smoke.assert_not_called()

    def test_wrong_context_stops_before_any_work(self):
        with patch.object(tel, 'k', return_value='wrong'), patch.object(tel, 'change') as change:
            with self.assertRaisesRegex(RuntimeError, 'cluster mismatch'):
                tel.run('release')
            change.assert_not_called()


if __name__ == '__main__':
    unittest.main()

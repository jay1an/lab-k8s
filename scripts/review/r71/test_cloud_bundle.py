"""Release boundaries only. No Git, credentials, kubectl or real app trees."""

import base64
from contextlib import ExitStack
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import cloud_release as release


class Compatibility(unittest.TestCase):
    def test_rollback_requires_intact_schema_and_no_unpublished_decisions(self):
        from r71 import service_compatibility, service_state
        from r79 import consumer

        package = release.STUDENT_OPERATOR, release.STUDENT_INVENTORY
        with (
            patch.object(consumer, 'read_cron'),
            patch.object(consumer, 'installed', return_value=package),
            patch.object(service_state, 'installed', return_value=service_state.STATES['r139']),
            patch.object(service_compatibility, 'verify_member_schema', return_value=True) as schema,
            patch.object(release, 'php', side_effect=['CLEAR', '']) as queue,
        ):
            release.can_restore()  # A student can already have a renamed account.
            with self.assertRaisesRegex(RuntimeError, 'handoffs'):
                release.can_restore()
            schema.side_effect = RuntimeError('incompatible schema')
            with self.assertRaisesRegex(RuntimeError, 'schema'):
                release.can_restore()
            self.assertEqual(queue.call_count, 2)

    def test_runtime_checked_against_the_right_tree(self):
        with patch.object(release, 'php', side_effect=['OK', 'OK', '']) as runtime:
            release.verify_paper_runtime(release.CLOUD_BASE)
            release.verify_paper_runtime(release.CLOUD_TARGET)
            # Only portal_link changes. Both sides already require R244
            # publication metadata and must check it during rollback too.
            first, second = runtime.call_args_list
            self.assertEqual(first.args, second.args)
            self.assertIn('PaperMetadata::view', first.args[0])
            self.assertNotIn('$argv', first.args[0])
            with self.assertRaisesRegex(RuntimeError, 'workflow'):
                release.verify_paper_runtime(release.CLOUD_TARGET)
            with self.assertRaisesRegex(RuntimeError, 'unknown'):
                release.verify_paper_runtime('other')
            self.assertEqual(runtime.call_count, 3)


class Bundle(unittest.TestCase):
    def tree(self, revision, prefix):
        if revision == release.cloud.baseline:
            return {key: b'old-static' for key in release.cloud.legacy_static}
        files = {'appinfo/routes.php': b'same'}
        if revision == release.CLOUD_TARGET:
            app = next(k for k, v in release.PREFIXES.items() if v == prefix)
            files.update({path: path.encode() for path in release.DELTA[app]})
        return files

    def test_only_reviewed_bytes_and_keep_previous_assets(self):
        with patch.object(release.cloud, 'tree', self.tree):
            payload = json.loads(release.plan())
        for app, (old, new, changes) in payload.items():
            self.assertTrue(old.keys() <= new.keys())
            self.assertEqual(changes.keys(), release.DELTA[app])
            for key, body in changes.items():
                self.assertEqual(base64.b64decode(body), key.encode())
        self.assertTrue(release.cloud.legacy_static <= payload['lab_library'][1].keys())

    def test_undeclared_change(self):
        def changed(ref, prefix):
            files = self.tree(ref, prefix)
            if ref == release.CLOUD_TARGET and prefix == release.DAV.path:
                files['appinfo/routes.php'] = b'changed'
            return files

        with (
            patch.object(release.cloud, 'tree', changed),
            self.assertRaisesRegex(RuntimeError, 'unexpected'),
        ):
            release.plan()

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.apply = stack.enter_context(patch.object(release.cloud, 'apply'))
        self.pod = stack.enter_context(patch.object(release.cloud, 'current', return_value='one'))
        self.web = stack.enter_context(patch.object(release, 'verify_web'))
        self.compatible = stack.enter_context(patch.object(release, 'can_restore'))
        self.idle = stack.enter_context(patch.object(release, 'drain'))
        stack.enter_context(patch.object(release, 'check_views'))
        stack.enter_context(patch.object(release.cloud, 'tree', self.tree))

    def phases(self):
        return [c.args[0] for c in self.apply.call_args_list]

    def test_role_check_failure_stops_before_exchange(self):
        self.web.side_effect = RuntimeError('role check unavailable')
        with self.assertRaisesRegex(RuntimeError, 'role check unavailable'):
            release.run('release')
        self.assertEqual(self.phases(), ['stage'])
        self.idle.assert_not_called()

    def test_idle_is_not_a_failed_connection_probe(self):
        with patch.object(release.subprocess, 'check_output') as probe:
            probe.side_effect = [b'busy\n', b'idle\n', b'activity', b'idle\n', b'', b'']
            self.assertFalse(release.quiet())
            self.assertFalse(release.quiet())
            self.assertTrue(release.quiet())
            with self.assertRaisesRegex(RuntimeError, 'connections'):
                release.quiet()
            probe.side_effect = release.subprocess.CalledProcessError(1, 'probe')
            with self.assertRaises(release.subprocess.CalledProcessError):
                release.quiet()

    def test_busy_does_not_switch(self):
        self.idle.side_effect = RuntimeError('active')
        with self.assertRaisesRegex(RuntimeError, 'active'):
            release.run('release')
        self.assertEqual(self.phases(), ['stage'])

    def test_restore_accepts_the_shared_directory_and_checks_the_operator(self):
        from r71.versions import STATES

        package = release.STUDENT_OPERATOR, release.STUDENT_INVENTORY
        release.check_restore_compatibility(package, STATES['r95'])
        release.check_restore_compatibility(package, STATES['r139'])
        for pair, version in [(None, 'r95'), (package, 'r91'), (package, 'enrolled')]:
            with self.assertRaises(RuntimeError):
                release.check_restore_compatibility(pair, STATES[version])

    def test_companion_check_is_read_only(self):
        release.run('installed')
        self.assertEqual(self.phases(), ['verify'])
        self.web.assert_not_called()

    def test_incompatible_grants_block_restore(self):
        self.compatible.side_effect = RuntimeError('requires project support')
        with self.assertRaisesRegex(RuntimeError, 'project'):
            release.run('restore')
        self.assertFalse(self.phases())

    def test_restore_checks_previous_ui(self):
        self.web.side_effect = [None, RuntimeError('bad release'), None]
        with self.assertRaisesRegex(RuntimeError, 'bad release'):
            release.run('release')
        self.assertEqual(self.phases(), ['stage', 'switch', 'verify', 'restore', 'inspect'])
        self.assertEqual(
            [c.args[0] for c in self.web.call_args_list],
            [release.CLOUD_BASE, release.CLOUD_TARGET, release.CLOUD_BASE],
        )
        self.assertEqual(self.idle.call_count, 2)
        self.assertEqual(self.compatible.call_count, 3)

    def test_no_restore_on_replacement_pod(self):
        self.web.side_effect = [None, RuntimeError('bad release')]
        self.pod.side_effect = ['one'] * 4 + ['two']
        with self.assertRaisesRegex(RuntimeError, 'Pod changed'):
            release.run('release')
        self.assertEqual(self.phases(), ['stage', 'switch', 'verify'])

    def test_unknown_action_never_stages(self):
        with self.assertRaisesRegex(RuntimeError, 'unknown'):
            release.run('install')
        self.assertFalse(self.phases())


if __name__ == '__main__':
    unittest.main()

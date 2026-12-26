"""Operator delivery is idempotent, tamper-evident and preserves unrelated jobs."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations' / 'r79'))
import consumer
import worker_package as package


class QueueDelivery(unittest.TestCase):
    a = ('1' * 40, 'a' * 64)
    b = ('2' * 40, 'b' * 64)

    def test_read_only_portal_preflight_does_not_wait_for_its_parent_or_heartbeat(self):
        from maintenance_lock import maintenance

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            backend = root / 'target/r71/backend.lock'
            backend.parent.mkdir(parents=True)
            queue = root / 'consumer.lock'
            with (
                patch.object(consumer, 'CONTROL', root),
                patch.object(consumer, 'LOCK', queue),
                patch.object(consumer, 'release_action') as release,
                patch.object(consumer, 'tick') as tick,
                patch('maintenance_lock.time.sleep', side_effect=AssertionError('nested lock')),
            ):
                with maintenance(backend, queue, timeout=0):
                    consumer.dispatch('verify')
                    release.assert_called_once_with('verify')
                    consumer.dispatch('tick', self.a[1])
                    tick.assert_not_called()

                def confirm_locks(action):
                    for path in (queue, backend):
                        with self.assertRaises(SystemExit), maintenance(path, timeout=0):
                            self.fail('mutable action without both locks: ' + action)

                release.side_effect = confirm_locks
                for action in ('prepare', 'disable', 'install', 'restore'):
                    consumer.dispatch(action)
                self.assertEqual(release.call_count, 5)

    def test_read_only_verification_rejects_schedule_or_runtime_changes(self):
        from r71 import versions

        current = versions.STATES[versions.CURRENT_STEP].controller
        changed = versions.R88_CONTROLLER
        schedule = consumer.entry(versions.STUDENT_OPERATOR, versions.STUDENT_INVENTORY)
        for second, final, message in (
            (changed, schedule, 'Runtime changed'),
            (current, b'', 'consumer changed'),
        ):
            with (
                self.subTest(message),
                tempfile.TemporaryDirectory() as tmp,
                patch.object(consumer, 'LOCK', Path(tmp) / 'consumer.lock'),
                patch.object(consumer, 'CONTROL', consumer.ROOT),
                patch('student_control.context'),
                patch('student_access.require_acceptance'),
                patch('release_bundle.k', side_effect=AssertionError('unexpected cluster access')),
                patch.object(consumer, 'read_cron', side_effect=[schedule, final]),
                patch.object(consumer, 'write_cron') as write,
                patch.object(package, 'validate_inventory'),
                patch('controller_release.deployed', side_effect=[current, second]),
                patch('controller_release.reconcile') as reconcile,
                patch.object(consumer, 'execute') as execute,
                patch.object(consumer, 'status') as status,
            ):
                with self.assertRaisesRegex(RuntimeError, message):
                    consumer.dispatch('verify')
                execute.assert_called_once_with(versions.STUDENT_OPERATOR, '--check')
                reconcile.assert_called_once_with(consumer.installed(schedule), current.digest, 'verify')
                write.assert_not_called()
                status.assert_not_called()

    def test_preserves_other_lines_and_replaces_only_own_release(self):
        base = b'LANG=C.UTF-8\n* * * * * /usr/bin/true # other\n'
        one = consumer.update(base, self.a)
        self.assertEqual(consumer.installed(one), self.a)
        self.assertEqual(consumer.update(one, self.a), one)
        after = b'# another comment\n'
        two = consumer.update(one + after, self.b)
        self.assertEqual(two, base + consumer.entry(*self.b) + after)
        self.assertEqual(consumer.update(two, None), base + after)
        self.assertFalse(consumer.update(b'', None))

    def test_rollback_only_to_pinned_operator_and_matching_runtime(self):
        from r71 import versions

        previous = (versions.R97_OPERATOR, versions.R97_INVENTORY)
        with (
            patch.object(versions, 'STUDENT_OPERATOR', self.a[0]),
            patch.object(versions, 'STUDENT_INVENTORY', self.a[1]),
            patch('controller_release.deployed', return_value=versions.R88_CONTROLLER) as deployed,
            patch('r71.service_compatibility.check_move') as guard,
        ):
            self.assertEqual(consumer.approved_package('restore', self.a, None), previous)
            guard.assert_called_once()
            deployed.return_value = versions.R87_CONTROLLER
            with self.assertRaisesRegex(RuntimeError, 'matching Runtime'):
                consumer.approved_package('restore', self.a, None)
            deployed.return_value = versions.R88_CONTROLLER
            with self.assertRaisesRegex(RuntimeError, 'unknown'):
                consumer.approved_package('restore', self.b, None)
            guard.side_effect = RuntimeError('new permissions active')
            with self.assertRaisesRegex(RuntimeError, 'permissions'):
                consumer.approved_package('restore', self.a, None)
            with patch.object(package, 'prepare', return_value=self.b[1]):
                with self.assertRaisesRegex(RuntimeError, 'different inventory'):
                    consumer.approved_package('install', self.a, None)

    def test_verify_requires_the_exact_frozen_package(self):
        from r71 import versions

        active = (versions.STUDENT_OPERATOR, versions.STUDENT_INVENTORY)
        self.assertEqual(consumer.approved_package('verify', active, None), active)
        with self.assertRaisesRegex(RuntimeError, 'inventory'):
            consumer.approved_package('verify', (active[0], '0' * 64), None)
        with patch.object(package, 'prepare', return_value='0' * 64):
            with self.assertRaisesRegex(RuntimeError, 'inventory'):
                consumer.approved_package('install', None, None)

    def test_aborts_on_duplicate_or_changed_entry(self):
        entry = consumer.entry(*self.a)
        cases = (
            entry + entry,
            entry.replace(b' -IBu ', b' -u '),
            entry[:-1],
            b'# local\n' + consumer.TAG + b'\n',
        )
        for source in cases:
            with self.assertRaises(RuntimeError):
                consumer.update(source, self.a)
        with self.assertRaises(RuntimeError):
            consumer.entry('../wrong', 'a' * 64)

    def test_package_rejects_an_added_import_or_symbolic_link(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            (folder / 'ok').touch(mode=0o600)
            digest = package.inventory(folder)
            other = folder / 'shadow.py'
            other.touch(mode=0o600)
            self.assertNotEqual(digest, package.inventory(folder))
            (folder / 'link').symlink_to(other)
            with self.assertRaises(RuntimeError):
                package.inventory(folder)

    def test_fresh_disk_can_render_with_only_packaged_templates(self):
        tools = package.ROOT / 'deploy/coder-candidate/r50/cloud/tools'
        with patch.object(sys, 'path', [str(tools), *sys.path]):
            import exchange_ctl

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for source in (package.OPTIONS,):
                self.assertTrue(any(source.is_relative_to(entry) for entry in package.SOURCE))
                (root / source).parent.mkdir(parents=True)
                (root / source).write_bytes((package.ROOT / source).read_bytes())
            package.check_plan(root, exchange_ctl)
            (root / package.OPTIONS).write_text('{}')
            with self.assertRaises(exchange_ctl.ConfigError):
                package.check_plan(root, exchange_ctl)

    def test_distribution_is_an_explicit_runtime_allowlist(self):
        self.assertEqual(len(package.SOURCE), len(set(package.SOURCE)))
        for item in package.SOURCE:
            self.assertTrue((package.ROOT / item).is_file(), item)
            self.assertNotIn('/tests/', item)
            self.assertNotIn('/target/', item)
        self.assertNotIn('scripts/operations/exchange_pilot.py', package.SOURCE)
        self.assertIn(str(package.RBAC), package.SOURCE)

    def test_existing_release_inventory_does_not_assume_new_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'old-layout').touch(mode=0o600)
            body = package.inventory(root)
            manifest = root / package.MANIFEST
            manifest.touch(mode=0o600)
            manifest.write_bytes(body)
            package.validate_inventory(root, package.sha(body))
            (root / 'old-layout').write_text('unexpected change')
            with self.assertRaisesRegex(RuntimeError, 'changed'):
                package.validate_inventory(root, package.sha(body))

    def test_service_health_expiry_and_wrong_version(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(consumer, 'STATE', Path(tmp)),
            patch.object(consumer, 'HEARTBEAT', Path(tmp) / 'status'),
            patch.object(consumer.time, 'time') as clock,
        ):
            clock.return_value = 10000
            consumer.write_status(self.a[0], 'complete', claims=0, deferred=0)
            self.assertEqual(consumer.status(self.a[0]), 'complete')
            with self.assertRaises(RuntimeError):
                consumer.status(self.b[0])
            clock.return_value += 200
            with self.assertRaises(RuntimeError):
                consumer.status(self.a[0])
            consumer.write_status(self.a[0], 'failed')
            with self.assertRaises(RuntimeError):
                consumer.status(self.a[0])

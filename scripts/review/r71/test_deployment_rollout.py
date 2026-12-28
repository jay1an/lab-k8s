"""Exercise lost replies and overlapping deployment changes without cluster access."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import release_bundle

OLD = {'spec': {'containers': [{'name': 'test', 'image': 'before'}]}}
NEW = {'spec': {'containers': [{'name': 'test', 'image': 'after'}]}}


class Cluster:
    """One Deployment. A write can fail on either side of committing its JSON patch."""

    def __init__(self):
        self.resource = {
            'metadata': {
                'uid': 'object-a',
                'generation': 5,
                'resourceVersion': '83',
                'annotations': {'keep': 'it'},
            },
            'spec': {'template': deepcopy(OLD)},
        }
        self.lost = set()
        self.reject = False
        self.before_write = None
        self.interrupt = False
        self.fail_wait = False
        self.malformed = False
        self.dry_runs = self.writes = self.waits = 0

    @property
    def meta(self):
        return self.resource['metadata']

    def run(self, *args, obj=None):
        assert args[:2] == ('-n', 'sample')
        if args[2] == 'get':
            return json.dumps(self.resource)
        if args[2] == 'rollout':
            self.waits += 1
            self.meta['resourceVersion'] = str(int(self.meta['resourceVersion']) + 1)
            if self.fail_wait and self.waits == 1:
                raise TimeoutError('not ready')
            return 'ready'
        assert args[2:4] == ('patch', 'deployment/sample')
        dry = '--dry-run=server' in args
        if dry:
            self.dry_runs += 1
        else:
            assert '--dry-run=none' in args
            self.writes += 1
            if self.reject:
                raise TimeoutError('before commit')
            if self.before_write:
                self.before_write(self)
        target = deepcopy(self.resource)
        for op in obj:
            node = target
            *parents, key = [p.replace('~1', '/').replace('~0', '~') for p in op['path'].split('/')[1:]]
            for parent in parents:
                node = node[parent]
            if op['op'] == 'test':
                if node.get(key) != op['value']:
                    raise RuntimeError('test failed')
            else:
                assert op['op'] in ('add', 'replace')
                node[key] = deepcopy(op['value'])
        meta = target['metadata']
        meta['generation'] += 1
        meta['resourceVersion'] = str(int(meta['resourceVersion']) + 1)
        # The server can supply defaults, including on dry-run.
        target['spec']['template']['spec']['containers'][0].setdefault('name', 'test')
        if not dry:
            self.resource = target
            if self.writes == 1 and self.interrupt:
                raise KeyboardInterrupt
            if self.writes in self.lost:
                raise TimeoutError('after commit')
            if self.malformed:
                return '{"metadata":'
        return json.dumps(target)


class Deployments(unittest.TestCase):
    def setUp(self):
        self.cluster = Cluster()
        self.check = Mock()
        self.guard = Mock()
        self.enterContext(patch.object(release_bundle, 'k', self.cluster.run))
        self.enterContext(patch('builtins.print'))

    def run_change(self, after=NEW, *, dry=False):
        release_bundle.deploy('sample', 'sample', OLD, after, self.check, dry, before_rollback=self.guard)

    def test_dry_run_does_not_write_or_run_traffic_checks(self):
        self.run_change(dry=True)
        self.assertEqual((self.cluster.dry_runs, self.cluster.writes), (1, 0))
        self.check.assert_not_called()
        self.guard.assert_not_called()

    def test_lost_success_with_server_defaults_and_status_churn(self):
        self.cluster.lost = {1}
        self.run_change({'spec': {'containers': [{'image': 'after'}]}})
        self.assertEqual(self.cluster.resource['spec']['template'], NEW)
        self.assertEqual(self.cluster.meta['annotations']['keep'], 'it')
        self.assertEqual((self.cluster.writes, self.cluster.waits), (1, 1))
        self.check.assert_called_once_with()
        self.guard.assert_not_called()

    def test_truncated_reply_does_not_hide_a_completed_change(self):
        del self.cluster.meta['annotations']
        self.cluster.malformed = True
        self.run_change()
        self.check.assert_called_once_with()
        self.assertEqual(self.cluster.writes, 1)

    def test_not_applied_no_blind_retry_or_rollback(self):
        self.cluster.reject = True
        with self.assertRaises((RuntimeError, TimeoutError)):
            self.run_change()
        self.assertEqual(self.cluster.writes, 1)
        self.assertEqual(self.cluster.resource['spec']['template'], OLD)
        self.check.assert_not_called()
        self.guard.assert_not_called()

    def test_both_responses_lost_still_restore_then_report_failed_check(self):
        self.cluster.lost = {1, 2}
        self.check.side_effect = ValueError('gateway mismatch')
        with self.assertRaisesRegex(ValueError, 'gateway mismatch'):
            self.run_change()
        self.assertEqual((self.cluster.writes, self.cluster.waits), (2, 2))
        self.assertEqual(self.cluster.resource['spec']['template'], OLD)
        self.guard.assert_called_once_with()

    def test_failed_rollout_and_interrupt_run_the_compatibility_guard(self):
        for failure, error in [('fail_wait', TimeoutError), ('interrupt', KeyboardInterrupt)]:
            with self.subTest(failure=failure):
                self.cluster = Cluster()
                setattr(self.cluster, failure, True)
                self.guard.reset_mock()
                with patch.object(release_bundle, 'k', self.cluster.run), self.assertRaises(error):
                    self.run_change()
                self.assertEqual(self.cluster.resource['spec']['template'], OLD)
                self.guard.assert_called_once_with()
                self.check.assert_not_called()

    def test_incompatible_state_prevents_rollback_even_after_lost_reply(self):
        self.cluster.lost = {1}
        self.check.side_effect = RuntimeError('verify')
        self.guard.side_effect = RuntimeError('keep managed homes')
        with self.assertRaisesRegex(RuntimeError, 'keep managed homes'):
            self.run_change()
        self.assertEqual(self.cluster.writes, 1)
        self.assertEqual(self.cluster.resource['spec']['template'], NEW)

    def test_generation_or_identity_drift_during_check_keeps_foreign_update(self):
        for key, value in [('generation', 9), ('uid', 'object-b'), ('annotations', {'keep': 'it'})]:
            with self.subTest(key=key):
                cluster = Cluster()
                self.check.side_effect = lambda: cluster.meta.update({key: value})
                with patch.object(release_bundle, 'k', cluster.run), self.assertRaises(RuntimeError):
                    self.run_change()
                self.assertEqual(cluster.writes, 1)
                self.guard.assert_not_called()

    def test_failure_after_concurrent_change_must_not_undo_same_template(self):
        def change():
            self.cluster.meta['generation'] += 2
            raise RuntimeError('changed while checking')

        self.check.side_effect = change
        with self.assertRaises(RuntimeError):
            self.run_change()
        self.assertEqual(self.cluster.writes, 1)
        self.assertEqual(self.cluster.resource['spec']['template'], NEW)
        self.guard.assert_not_called()

    def test_recreation_between_plan_and_patch_leaves_replacement_alone(self):
        self.cluster.before_write = lambda cluster: cluster.meta.update(uid='object-b')
        with self.assertRaises(RuntimeError):
            self.run_change()
        self.assertEqual(self.cluster.writes, 1)
        self.assertEqual(self.cluster.resource['spec']['template'], OLD)
        self.check.assert_not_called()
        self.guard.assert_not_called()

    def test_another_author_delivering_the_same_template_cannot_claim_our_checks(self):
        def concurrent_release(cluster):
            cluster.resource['spec']['template'] = deepcopy(NEW)
            cluster.meta['generation'] += 1
            cluster.meta['annotations']['lab.example/release-operation'] = 'theirs'

        self.cluster.before_write = concurrent_release
        with self.assertRaises(RuntimeError):
            self.run_change()
        self.assertEqual(self.cluster.writes, 1)
        self.check.assert_not_called()
        self.guard.assert_not_called()

    def test_intervening_update_after_rollback_guard_blocks_reverse_patch(self):
        self.check.side_effect = RuntimeError('verify')

        def concurrent_update():
            self.cluster.meta['generation'] += 1

        self.guard.side_effect = concurrent_update
        with self.assertRaises(RuntimeError):
            self.run_change()
        self.assertEqual(self.cluster.writes, 1)
        self.assertEqual(self.cluster.resource['spec']['template'], NEW)

    def test_deleting_deployment_or_changed_source_fails_before_write(self):
        self.cluster.resource['spec']['template'] = NEW
        with self.assertRaises(RuntimeError):
            self.run_change()
        self.cluster.resource['spec']['template'] = OLD
        self.cluster.meta['deletionTimestamp'] = 'pending'
        with self.assertRaises(RuntimeError):
            self.run_change()
        self.assertEqual((self.cluster.dry_runs, self.cluster.writes), (0, 0))

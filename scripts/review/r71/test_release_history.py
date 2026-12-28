"""Synthetic Kubernetes records. No credentials, clients or workloads."""

from contextlib import nullcontext, redirect_stdout
import copy
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import release_history as history
from release_bundle import Release, sha
from service_images import BASES, SHELL_01, service_template


def release(app, number):
    data = b'\x7fELF\x02\x01' + bytes(12) + b'>\x00' + bytes([number])
    return Release(history.SERVICES[app], app, data, sha(data))


def original(app):
    return {
        'metadata': {'labels': {'app': app}},
        'spec': {
            'nodeSelector': {'kubernetes.io/hostname': 'lab-control-01' if app == 'lab-runtime' else 'lab-control-02'},
            'containers': [{
                'name': app, 'imagePullPolicy': 'Never', 'image': BASES[app],
                'securityContext': {'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True},
                'env': [{'name': 'SCOPE', 'value': 'unchanged'}],
            }],
            'securityContext': {'runAsNonRoot': True, 'runAsUser': 42, 'runAsGroup': 42},
        },
    }


def metadata(number):
    return dict(generation=1, namespace='lab-runtime-system', uid=f'uid-{number}',
                name=f'rs-{number}', resourceVersion=str(number * 10),
                annotations={'deployment.kubernetes.io/revision': str(number)},
                creationTimestamp=f'2026-12-{number:02d}T12:00:00Z')


def replica(number, current):
    count = int(current)
    template = service_template(release('lab-runtime', number), original('lab-runtime'))
    template['metadata']['labels'][history.HASH_LABEL] = str(number)
    init, = template['spec']['initContainers']
    init.update(terminationMessagePath='/dev/termination-log', terminationMessagePolicy='File')
    owner = dict(uid='service', kind='Deployment', name='lab-runtime', controller=True)
    return dict(
        kind='ReplicaSet', metadata=dict(metadata(number), ownerReferences=[owner]),
        spec=dict(replicas=count, template=template, selector={'matchLabels': {history.HASH_LABEL: str(number)}}),
        status=dict(readyReplicas=count, replicas=count, observedGeneration=1),
    )


class RetentionTest(unittest.TestCase):
    app = 'lab-runtime'

    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.sets = [replica(i, i == 6) for i in range(1, 7)]
        self.dep = dict(
            kind='Deployment', metadata=dict(metadata(6), name=self.app, uid='service'),
            spec=dict(revisionHistoryLimit=10, replicas=1, template=history.template(self.sets[-1])),
            status=dict(readyReplicas=1),
        )
        self.pair = (self.dep, self.sets)
        self.workloads = self.enterContext(patch.object(history.release_cache, 'workloads', return_value=self.pair))
        self.enterContext(patch.object(history, 'maintenance', return_value=nullcontext()))
        self.enterContext(patch.object(history.release_cache, 'k', side_effect=AssertionError('unexpected cache I/O')))
        self.k = self.enterContext(patch.object(history, 'k', side_effect=self.patch))
        self.archive = self.enterContext(patch.object(history.release_cache, 'preserve'))

    def patch(self, *args):
        self.assertEqual(args[:5], ('patch', 'deployment', self.app, '-n', 'lab-runtime-system'))
        ops = json.loads(args[args.index('--patch') + 1])
        self.assertEqual([op['path'] for op in ops[:-1]], [
            '/metadata/uid', '/metadata/resourceVersion', '/metadata/generation', '/spec/revisionHistoryLimit'
        ])
        self.assertTrue(all(op['op'] == 'test' for op in ops[:-1]))
        self.assertEqual(ops[-1]['op'], 'replace')
        self.assertEqual(ops[-1]['path'], '/spec/revisionHistoryLimit')
        self.assertNotIn('SCOPE', str(args))
        updated = copy.deepcopy(self.dep)
        updated['spec'][history.LIMIT] = ops[-1]['value']
        return json.dumps(updated)

    def retired(self):
        bundles = [release(self.app, i) for i in (2, 1)]
        self.listing = self.enterContext(patch.object(history, 'inventory', return_value={b.key: {0} for b in bundles}))
        self.candidate = self.enterContext(patch.object(history.release_cache, 'candidate', side_effect=bundles))
        self.confirm = self.enterContext(patch.object(history.release_cache, 'confirm', return_value=[(0, {})]))
        return bundles

    def test_preview_and_rehearsal_share_the_live_installer_and_keep_three(self):
        self.retired()
        self.dep['spec']['template']['metadata']['annotations'][history.RESTART] = '2026-12-26T12:00:00Z'
        self.sets[-1]['spec']['template']['metadata']['annotations'][history.RESTART] = '2026-12-26T12:00:00Z'
        history.configure(self.app)
        self.assertEqual(self.candidate.call_count, 2)
        self.archive.assert_not_called()
        self.k.assert_called_once()
        self.assertIn('--dry-run=server', self.k.call_args.args)
        self.assertEqual(json.loads(self.k.call_args.args[7])[-1]['value'], 3)

    def test_apply_only_after_all_archives_pass_and_always_previews(self):
        bundles = self.retired()
        history.configure(self.app, apply=True)
        self.assertEqual([c.args[0] for c in self.archive.call_args_list], bundles)
        self.assertEqual([c.args[8] for c in self.k.call_args_list], ['--dry-run=server', '--dry-run=none'])

    def test_skip_if_applied_and_reset_changes_only_limit(self):
        self.dep['spec'][history.LIMIT] = history.HISTORY
        self.sets = self.sets[-4:]
        self.workloads.return_value = self.dep, self.sets
        history.configure(self.app, apply=True)
        self.k.assert_not_called()
        history.configure(self.app, reset=True)
        self.k.assert_called_once()
        self.assertEqual(json.loads(self.k.call_args.args[7])[-1]['value'], 10)
        self.archive.assert_not_called()

    def test_concurrent_deployment_change_aborts_before_patch(self):
        self.retired()
        changed = copy.deepcopy(self.pair)
        changed[0]['metadata']['resourceVersion'] = 'later'
        self.workloads.side_effect = [self.pair, changed]
        with self.assertRaisesRegex(RuntimeError, 'changed'):
            history.configure(self.app, apply=True)
        self.k.assert_not_called()

    def test_unexpected_template_difference_keeps_every_revision(self):
        self.retired()
        self.sets[0]['spec']['template']['spec']['containers'][0]['env'][0]['value'] = 'different'
        with self.assertRaisesRegex(RuntimeError, 'non-binary'):
            history.configure(self.app, apply=True)
        self.archive.assert_not_called()
        self.k.assert_not_called()

    def test_incomplete_snapshot_and_damaged_part_block_patch(self):
        self.retired()
        self.listing.return_value = {}
        with self.assertRaisesRegex(RuntimeError, 'missing release'):
            history.configure(self.app, apply=True)
        self.listing.return_value = {release(self.app, 2).key: {0}}
        self.confirm.side_effect = RuntimeError('damaged')
        with self.assertRaisesRegex(RuntimeError, 'damaged'):
            history.configure(self.app, apply=True)
        self.k.assert_not_called()
        self.archive.assert_not_called()

    def test_archive_failure_cannot_shorten_history(self):
        self.retired()
        self.archive.side_effect = [None, RuntimeError('readback failed')]
        with self.assertRaisesRegex(RuntimeError, 'readback failed'):
            history.configure(self.app, apply=True)
        self.k.assert_not_called()

    def test_ambiguous_order_and_nonzero_or_pending_replicas(self):
        self.sets[0]['metadata']['creationTimestamp'] = self.sets[-1]['metadata']['creationTimestamp']
        with self.assertRaisesRegex(RuntimeError, 'order'):
            history.inspect(self.app)
        self.sets[0]['status']['replicas'] = 1
        with self.assertRaisesRegex(RuntimeError, 'reconciliation'):
            history.inspect(self.app)
        self.dep['spec']['paused'] = True
        with self.assertRaisesRegex(RuntimeError, 'in progress'):
            history.inspect(self.app)
        self.k.assert_not_called()

    def test_resources_and_unexpected_template_mutation_in_preview(self):
        with self.assertRaisesRegex(RuntimeError, 'limited'):
            history.configure('lab-resources', apply=True)
        self.retired()
        mutation = copy.deepcopy(self.dep)
        mutation['spec'].update(template={}, revisionHistoryLimit=3)
        self.k.side_effect = [json.dumps(mutation)]
        with self.assertRaisesRegex(RuntimeError, 'unexpected change'):
            history.configure(self.app, apply=True)
        self.k.assert_called_once()
        self.assertIn('--dry-run=server', self.k.call_args.args)

    def test_correct_node_installer_and_shutdown(self):
        for app in BASES:
            before = original(app)
            result = service_template(release(app, 1), before)
            self.assertEqual(before, original(app))
            (init,) = result['spec']['initContainers']
            self.assertEqual(init['image'], SHELL_01 if app == 'lab-runtime' else BASES['lab-policy'])
            if app == 'lab-policy':
                self.assertEqual(result['spec']['containers'][0]['lifecycle']['preStop']['sleep']['seconds'], 5)
            before['spec']['nodeSelector']['kubernetes.io/hostname'] = 'unexpected'
            with self.assertRaisesRegex(RuntimeError, 'base drift'):
                service_template(release(app, 1), before)


if __name__ == '__main__':
    unittest.main()

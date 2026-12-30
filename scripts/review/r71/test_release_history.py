"""Synthetic Kubernetes records. No credentials, clients or workloads."""

from contextlib import nullcontext, redirect_stderr, redirect_stdout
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
        self.lock = self.enterContext(patch.object(history, 'maintenance', return_value=nullcontext()))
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

    def programs(self, numbers):
        bundles = [release(self.app, i) for i in numbers]
        self.listing = self.enterContext(patch.object(history, 'inventory', return_value={b.key: {0} for b in bundles}))
        self.candidate = self.enterContext(patch.object(history.release_cache, 'candidate', side_effect=bundles))
        self.confirm = self.enterContext(patch.object(history.release_cache, 'confirm', return_value=[(0, {})]))
        return bundles

    def retired(self):
        return self.programs((2, 1))

    def retained(self, *, restart=False):
        self.dep['spec'][history.LIMIT] = history.HISTORY
        del self.sets[:-4]
        if restart:
            # A rollout may reuse the current executable but have its own revision.
            self.sets[-2]['spec']['template'] = replica(6, False)['spec']['template']
            self.sets[-2]['spec']['template']['metadata']['labels'][history.HASH_LABEL] = '5'
            self.sets[-2]['spec']['template']['metadata']['annotations'][history.RESTART] = '2026-12-15T08:30:00Z'
        return self.programs((6, 4, 3) if restart else (6, 5, 4, 3))

    def assert_read_only(self):
        self.k.assert_not_called()
        self.archive.assert_not_called()
        self.lock.assert_not_called()

    def test_verify_checks_each_template_and_deduplicates_restarted_program(self):
        self.retained(restart=True)
        args = ['release_history.py', self.app, '--verify']
        with patch.object(sys, 'argv', args), redirect_stdout(io.StringIO()) as log:
            history.main()
        self.assertEqual(log.getvalue().count('Reconstructed revision'), 4)
        self.assertIn('templates 4 programs 3 parts 3 read-only', log.getvalue())
        self.assertEqual(self.confirm.call_count, 3)
        self.assertEqual(self.workloads.call_count, 2)
        self.assert_read_only()

    def test_verify_never_accepts_apply_or_reset(self):
        for option in ('--apply', '--reset'):
            with self.subTest(option=option), patch.object(sys, 'argv', ['audit', self.app, option, '--verify']):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                    history.main()
                self.assertEqual(error.exception.code, 2)
        self.workloads.assert_not_called()
        self.assert_read_only()

    def test_verify_requires_matching_limit_and_complete_history(self):
        self.retained()
        self.dep['spec'][history.LIMIT] = history.DEFAULT
        with self.assertRaisesRegex(RuntimeError, 'retained revisions'):
            history.verify_retained(self.app)
        self.dep['spec'][history.LIMIT] = history.HISTORY
        del self.sets[0]
        with self.assertRaisesRegex(RuntimeError, 'retained revisions'):
            history.verify_retained(self.app)
        self.candidate.assert_not_called()
        self.assert_read_only()

    def test_verify_stops_on_missing_active_or_damaged_old_parts(self):
        programs = self.retained()
        del self.listing.return_value[programs[0].key]
        with self.assertRaisesRegex(RuntimeError, 'missing release'):
            history.verify_retained(self.app)
        self.listing.return_value[programs[0].key] = {0}
        self.confirm.side_effect = [[(0, {})]] * 3 + [[]]
        with self.assertRaisesRegex(RuntimeError, 'cannot restore'):
            history.verify_retained(self.app)
        self.assert_read_only()

    def test_verify_checks_nonbinary_changes_in_a_repeated_program(self):
        self.retained(restart=True)
        self.sets[-2]['spec']['template']['spec']['containers'][0]['env'][0]['value'] = 'changed'
        with self.assertRaisesRegex(RuntimeError, 'non-binary'):
            history.verify_retained(self.app)
        self.assertEqual(self.candidate.call_count, 1)
        self.assert_read_only()

    def test_verify_rechecks_identity_after_readback(self):
        self.retained()
        changed = copy.deepcopy(self.pair)
        changed[1][0]['metadata']['uid'] = 'replaced'
        self.workloads.side_effect = [self.pair, changed]
        with self.assertRaisesRegex(RuntimeError, 'history changed'):
            history.verify_retained(self.app)
        self.assert_read_only()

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


class PolicyProjectionTests(unittest.TestCase):
    def test_known_releases_rebuild_exact_disk_mount_and_volume_order(self):
        old = release('lab-policy', 8)
        new = release('lab-policy', 9)
        previous = service_template(old, original('lab-policy'))
        current = service_template(new, previous)
        history.disk_release.mount(current, True, change=True)
        # Appending a new volume after the release parts used to move those
        # parts on the next build, making even the current revision differ.
        self.assertEqual(service_template(new, current), current)
        from types import SimpleNamespace
        def state(bundle, enabled):
            return SimpleNamespace(api=SimpleNamespace(digest=bundle.digest), mounted_disks=enabled)
        def record(version, spec):
            return dict(kind='Deployment', metadata=metadata(version), spec={'template': spec})
        with patch.object(history, 'STATES', {'before': state(old, False), 'after': state(new, True)}):
            history.match_revision(old, current, record(1, previous))
            history.match_revision(new, previous, record(2, current))
            history.match_revision(new, current, record(2, current))
            bad = copy.deepcopy(current)
            bad['spec']['containers'][0]['volumeMounts'][-1]['readOnly'] = False
            with self.assertRaisesRegex(RuntimeError, 'non-binary differences'):
                history.match_revision(new, previous, record(2, bad))
            with self.assertRaisesRegex(RuntimeError, 'unrecognised'):
                history.match_revision(release('lab-policy', 10), current, record(3, current))

    def test_missing_or_aliased_volume_never_gets_silently_replaced(self):
        bundle = release('lab-policy', 1)
        for duplicate in (True, False):
            current = service_template(bundle, original('lab-policy'))
            volumes = current['spec']['volumes']
            if duplicate:
                volumes.append(copy.deepcopy(volumes[0]))
            else:
                volumes.pop()
            with self.assertRaisesRegex(RuntimeError, 'missing or repeated release volume'):
                service_template(bundle, current)


if __name__ == '__main__':
    unittest.main()

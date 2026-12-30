"""No live cluster. Check the ZIP code reference, quiet window and rollback boundaries."""
from copy import deepcopy
from contextlib import ExitStack
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from control02 import paper_export_probe as probe
from lab_health import papers
import paper_export as rollout
from paper_receiver import NEW, OLD


def template(pin):
    config = dict(name=papers.CONFIGS[pin], items=deepcopy(papers.ITEMS), defaultMode=0o644)
    return dict(
        nodeSelector={'kubernetes.io/hostname': 'lab-control-02'}, tolerations=[],
        automountServiceAccountToken=False,
        volumes=[dict(name='db', persistentVolumeClaim={'claimName': 'test'}),
                 dict(name='papers-code', configMap=config)],
        containers=[dict(name=name, image=image, imagePullPolicy='Never', resources={},
                         securityContext={'runAsUser': 99}, env=[dict(name='DO_NOT_INHERIT', value='fixture')],
                         volumeMounts=[deepcopy(papers.MOUNT)] if name == 'app' else [])
                    for name, image in probe.IMAGES.items()],
    )


def state(pin, uid='initial'):
    controller = dict(metadata=dict(uid='owner', resourceVersion='17', generation=2, labels=papers.OWNER),
                      spec=dict(template=dict(spec=template(pin)), replicas=1, updateStrategy={'type': 'OnDelete'}),
                      status=dict(updateRevision='revision', readyReplicas=1, observedGeneration=2, updatedReplicas=1))
    pod = dict(metadata=dict(uid=uid, labels={'controller-revision-hash': 'revision'},
                             ownerReferences=[dict(uid='owner', controller=True)]),
               status=dict(phase='Running', conditions=[dict(type='Ready', status='True')]),
               spec=template(pin))
    return rollout.Baseline(controller, pod, {}, pin)


class ReadOnlyCode(unittest.TestCase):
    def test_real_timer_deadlines_block_busy_or_imminent_jobs(self):
        jobs = ('lab-library-r45', 'research-archive-watch', 'research-archive-backup', 'research-archive-security')
        now = 1234
        timers = [dict(activates=name + '.service', next=(now + 25) * 10**6) for name in jobs]
        statuses = '\n\n'.join('Id=' + name + '.service\nActiveState=inactive\nResult=success' for name in jobs)
        cases = [
            (timers, statuses, True),
            (timers[:-1], statuses, False),
            ([*timers[:2], dict(timers[2], next=(now + 2) * 10**6), timers[3]], statuses, False),
            ([dict(timers[0], next=None), *timers[1:]], statuses, False),
            (timers, statuses.replace('inactive', 'activating', 1), False),
            (timers, statuses.replace('success', 'exit-code', 1), False),
        ]
        for schedule, states, expected in cases:
            with (self.subTest(schedule=schedule, states=states),
                  patch.object(rollout.time, 'time', return_value=now),
                  patch.object(rollout.local, 'run', side_effect=[json.dumps(schedule), states])):
                self.assertEqual(rollout.quiet_jobs(), expected)
        with patch.object(rollout.time, 'time', return_value=1200), patch.object(rollout.local, 'run') as run:
            self.assertFalse(rollout.quiet_jobs())
            run.assert_not_called()

    def test_package_and_health_require_exact_mounted_bytes(self):
        config = probe.package()
        ref = template(NEW)['volumes'][1]['configMap']
        line = json.dumps(ref) + '\t' + json.dumps([papers.MOUNT])
        kube = Mock()
        kube.get.side_effect = [line, line, config]
        result, = papers.export_status(kube)
        self.assertEqual(result.status, 'ok')
        self.assertIn(NEW[:12], result.detail)
        self.assertEqual(kube.get.call_args.args[:2], ('configmap', papers.CONFIGS[NEW]))
        for kind in ['data', 'binaryData', 'labels', 'mutable']:
            bad = deepcopy(config)
            if kind == 'data':
                bad['data']['paper_archive_archive.py'] += '\n'
            elif kind == 'binaryData':
                bad['binaryData'] = {'extra': 'YQ=='}
            elif kind == 'labels':
                bad['metadata']['labels'] = {}
            else:
                bad['immutable'] = False
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                papers.validate_config(bad, papers.CONFIGS[NEW])
        self.assertRaises(ValueError, papers.mounted_files, Mock(return_value='{}'))

    def test_different_references_and_remapped_paths_fail_before_map_read(self):
        obj = template(NEW)
        name = obj['volumes'][1]['configMap']
        line = json.dumps(name) + '\t' + json.dumps([papers.MOUNT])
        for change in ('version', 'path', 'readOnly', 'name'):
            ref, mount = deepcopy(name), deepcopy(papers.MOUNT)
            if change == 'version':
                ref['name'] = papers.CONFIGS[OLD]
            elif change == 'path':
                ref['items'][0]['path'] = 'other.py'
            elif change == 'readOnly':
                mount['readOnly'] = False
            else:
                ref['name'] = 'unrelated'
            kube = Mock()
            kube.get.side_effect = [line, json.dumps(ref) + '\t' + json.dumps([mount])]
            with self.subTest(change=change), self.assertRaises(ValueError):
                papers.deployed(kube)
            self.assertEqual(kube.get.call_count, 2)

    def test_trial_retains_images_but_drops_live_files_and_environment(self):
        spec = probe.probe(template(OLD), NEW)['spec']
        self.assertFalse(spec['automountServiceAccountToken'])
        self.assertEqual(len(spec['volumes']), 2)
        self.assertEqual(spec['volumes'][0]['emptyDir']['medium'], 'Memory')
        self.assertEqual(spec['volumes'][1]['configMap']['name'], papers.CONFIGS[NEW])
        self.assertNotIn('persistentVolumeClaim', json.dumps(spec))
        for item in spec['containers']:
            self.assertNotIn('env', item)
            self.assertFalse(item['securityContext']['allowPrivilegeEscalation'])
            self.assertEqual(item['imagePullPolicy'], 'Never')
            self.assertEqual(item['image'], probe.IMAGES[item['name']])

    def test_change_is_guarded_and_reversible(self):
        old = state(OLD)
        rollout.check_pair(old.controller, old.pod)
        changed, edits = rollout.replacement(old.controller, NEW)
        self.assertEqual(changed, state(NEW).controller['spec'])
        self.assertEqual([edit['op'] for edit in edits], ['test', 'test', 'test', 'replace'])
        self.assertEqual([edit['value'] for edit in edits[:3]], ['owner', '17', papers.CONFIGS[OLD]])
        self.assertEqual(edits[-1]['path'], '/spec/template/spec/volumes/1/configMap/name')
        self.assertEqual(rollout.replacement(state(NEW).controller, OLD)[0], old.controller['spec'])
        old.pod['spec']['containers'][0]['image'] = 'changed'
        with self.assertRaises(RuntimeError):
            rollout.check_pair(old.controller, old.pod)
        with patch.object(probe, 'api', return_value={'status': 'Success'}) as api:
            probe.evict('cloud-0', 'only-this-pod')
            request = api.call_args.kwargs['body']
            self.assertEqual(request['deleteOptions'], {'preconditions': {'uid': 'only-this-pod'}})


class Switch(unittest.TestCase):
    def setUp(self):
        self.before = state(OLD)
        self.after = state(NEW, 'replacement')
        ctx = self.enterContext(ExitStack())
        self.get = ctx.enter_context(patch.object(rollout, 'get'))
        self.change = ctx.enter_context(patch.object(rollout, 'change'))
        self.evict = ctx.enter_context(patch.object(rollout, 'evict'))
        self.verify = ctx.enter_context(patch.object(rollout, 'verify_after'))
        self.idle = ctx.enter_context(patch.object(rollout, 'idle', return_value=True))
        self.change.side_effect = [self.after.controller, self.before.controller]

    def test_active_user_stops_switch_without_restart(self):
        self.idle.return_value = False
        self.get.side_effect = [self.after.controller, self.before.pod, self.after.controller,
                                self.before.controller, self.before.pod]
        with self.assertRaisesRegex(RuntimeError, 'idle'):
            rollout.switch(self.before, NEW)
        self.evict.assert_not_called()
        self.verify.assert_called_once_with(self.before, OLD)

    def test_success_changes_once_and_checks_its_target(self):
        self.get.side_effect = [self.after.controller, self.before.pod]
        rollout.switch(self.before, NEW)
        self.change.assert_called_once_with(self.before.controller, NEW)
        self.evict.assert_called_once_with('cloud-0', 'initial')
        self.verify.assert_called_once_with(self.before, NEW)

    def test_after_failure_reverts_only_the_candidate(self):
        self.get.side_effect = [self.after.controller, self.before.pod, self.after.controller,
                                self.before.controller, self.after.pod]
        self.verify.side_effect = [RuntimeError('ZIP failed'), None]
        with self.assertRaisesRegex(RuntimeError, 'ZIP failed'):
            rollout.switch(self.before, NEW)
        self.assertEqual([c.args[1] for c in self.evict.call_args_list], ['initial', 'replacement'])
        self.assertEqual([c.args[1] for c in self.verify.call_args_list], [NEW, OLD])

    def test_ambiguous_write_and_concurrent_edit_do_not_overwrite_intervening_change(self):
        self.change.side_effect = TimeoutError()
        other = deepcopy(self.after.controller)
        other['spec']['replicas'] = 0
        self.get.return_value = other
        with self.assertRaisesRegex(RuntimeError, 'unrelated'):
            rollout.switch(self.before, NEW)
        self.change.assert_called_once()
        self.evict.assert_not_called()

    def test_already_installed_never_touches_the_pod(self):
        with patch.object(rollout, 'inspect', return_value=self.after), patch.object(rollout, 'rehearse') as trial:
            rollout.run('install')
        trial.assert_not_called()
        self.change.assert_not_called()
        self.evict.assert_not_called()

    def test_unknown_action_cannot_default_to_install(self):
        with patch.object(rollout, 'inspect') as inspect, self.assertRaisesRegex(RuntimeError, 'unknown'):
            rollout.run('typo')
        inspect.assert_not_called()
        self.change.assert_not_called()
        self.evict.assert_not_called()


if __name__ == '__main__':
    unittest.main()

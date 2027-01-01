"""Bound the live acceptance checks to the observed GPU job and its QA workspace."""

import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from live_gpu import accept, evidence, owner_manifest
from live_gpu.qwen import run


class CampaignGuard(unittest.TestCase):
    def test_start_only_if_all_jobs_are_finished(self):
        with patch.object(run, 'read', return_value=True) as read:
            run.check_idle()
            self.assertIn('finished_at IS NULL', read.call_args.args[1])
        for value in (False, None, 'false', 1):
            with (
                self.subTest(value=value),
                patch.object(run, 'read', return_value=value),
                self.assertRaisesRegex(RuntimeError, 'postpone'),
            ):
                run.check_idle()


class ShortJob(unittest.TestCase):
    def setUp(self):
        self.data = dict(task='example', owner='student')
        self.attempt = Mock(cards=1, data=self.data, save=self.data.update)
        self.grant = dict(state='IN_USE', uses_consumed=1, dispatched_at='2027-01-01T01:00:00Z',
                          run_deadline='2027-01-01T01:05:00Z')
        self.job = dict(id='example', status='starting', placement=dict(node='node-a', confirmed=False))
        self.pod = {
            'metadata': {'labels': {'lab.example/training-id': 'example', 'lab.example/owner-id': 'student',
                                    'lab.example/managed-by': 'lab-runtime', 'lab.example/training-phase': 'train'}},
            'status': {'phase': 'Running'},
            'spec': {'nodeName': 'node-a', 'containers': [{'resources': {
                'limits': {'nvidia.com/gpu': '1'}, 'requests': {'nvidia.com/gpu': '1'}}}]},
        }

    def sample(self):
        with patch.object(accept.auth, 'get', return_value={'items': [self.pod]}):
            evidence.sample(self.attempt, 'qa', self.job, self.grant)

    def test_live_pod_precedes_api_and_must_match_terminal_node(self):
        self.sample()
        self.assertEqual(self.data['pod_node'], 'node-a')
        hardware = dict(node='node-b', confirmed=True, cuda='12.8', pytorch='2.7.1+cu128',
                        compute_capability='7.5', driver_cuda='13.0', driver='test')
        final = dict(self.job, placement=hardware, finished_at='2027-01-01T01:00:04Z', exit_code=0,
                     status='succeeded', spec={}, log_tail='Tesla T4 test')
        self.attempt.spec.return_value = {}
        self.attempt.grant.return_value = dict(self.grant, state='EXHAUSTED', run_deadline=None)
        with patch.object(accept.auth, 'api', return_value=final):
            with self.assertRaisesRegex(RuntimeError, 'final placement'):
                evidence.observe_dispatch(self.attempt, None, 'qa')
            hardware['node'] = 'node-a'
            self.assertEqual(evidence.observe_dispatch(self.attempt, None, 'qa'), final)

    def test_no_evidence_from_pending_foreign_or_wrong_sized_pod(self):
        self.pod['status']['phase'] = 'Pending'
        self.sample()
        self.pod['status']['phase'] = 'Running'
        labels = self.pod['metadata']['labels']
        with patch.dict(labels, {'lab.example/training-id': 'another'}):
            with self.assertRaisesRegex(RuntimeError, 'unexpected training pod'):
                self.sample()
        self.pod['spec']['containers'][0]['resources']['requests']['nvidia.com/gpu'] = '2'
        with self.assertRaisesRegex(RuntimeError, 'card count'):
            self.sample()
        self.assertNotIn('pod_node', self.data)


class OwnerStream(unittest.TestCase):
    """No manifest reaches a different build or account."""

    def setUp(self):
        self.web = Mock(CONTEXT='qa-only')
        self.trial = self.web.trials.return_value
        self.trial.choices = {'cpu': 'test-cpu'}
        self.trial.mod.svc.pin.catalog.refs = {'test-cpu': 'pinned'}
        uid = owner_manifest.QA
        agent = self.trial.g
        agent.owner = uid
        agent.version = 'verified'
        agent.state = dict(env='cpu', build='build', wid='ws')
        agent.ws.return_value = dict(status='running', id='build', template_version_id='verified')
        self.labels = {
            'app': 'coder-workspace', 'lab.example/owner-id': uid,
            'lab.example/managed-by': 'lab-runtime', 'lab.example/workspace-id': 'ws',
        }
        self.dev = dict(name='dev', image='pinned', resources=dict(limits={}))
        agent.pods.return_value = [dict(
            metadata=dict(name='qa-pod', namespace='coder-u-' + uid, labels=self.labels),
            status=dict(phase='Running'), spec=dict(containers=[self.dev]),
        )]

    @patch.object(owner_manifest.subprocess, 'run')
    def test_stream_only_to_exact_workspace(self, execute):
        changed = [
            (self.trial.g.state, dict(build='other')),
            (self.labels, {'lab.example/owner-id': 'other'}),
            (self.labels, {'lab.example/workspace-id': 'other'}),
            (self.dev, dict(image='other')),
            (self.dev['resources']['limits'], {'nvidia.com/gpu': '1'}),
        ]
        for target, edits in changed:
            with patch.dict(target, edits), self.assertRaises(RuntimeError):
                owner_manifest.owner_sweep(self.web, None, {}, False)
        execute.assert_not_called()
        manifest = {'LabRuns': {'test-only-fixture': {}}}
        execute.return_value = Mock(returncode=0, stdout='')
        with self.assertRaisesRegex(RuntimeError, 'unconfirmed'):
            owner_manifest.owner_sweep(self.web, None, manifest, False)
        command, = execute.call_args.args
        self.assertNotIn('test-only-fixture', ' '.join(command))
        self.assertIn('test-only-fixture', execute.call_args.kwargs['input'])
        self.assertIn('qa-pod', command)
        self.assertNotIn('-t', command)

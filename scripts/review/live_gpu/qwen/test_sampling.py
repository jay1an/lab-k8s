"""The controller may observe a short live job only when it ends."""

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from live_gpu import accept, evidence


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

"""Offline checks of rollout observations. All objects are synthetic."""

import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from lab_health.personal import observations
from r76.history import obsolete

NS = 'coder-u-11111111-2222-3333-4444-555555555555'
HOME = 'home-11111111222233334444555555555555'
STORAGE = '2' * 32
MODES = [(NS, STORAGE, 'ready', '', '')]
CLAIMS = [
    [NS, HOME, 'lab-home-longhorn', 'Bound'],
    [NS, 'exchange-' + STORAGE, 'lab-exchange-longhorn', 'Bound'],
]
READY = [NS, 'exchange-dav-' + STORAGE, '', '1', '1', '1', 'digest', HOME]
OLD = [NS, 'exchange-dav-' + STORAGE, '', '0', '0', '', '', '']


class PersonalFiles(unittest.TestCase):
    def state(self, rows):
        (report,) = observations(CLAIMS, rows, 'digest', MODES, 'project-build')
        self.assertNotIn(NS, report.detail)
        self.assertNotIn(HOME, report.detail)
        return report.status

    def test_matching_claim_and_inactive_legacy_history(self):
        self.assertEqual(self.state([READY, OLD]), 'ok')
        self.assertEqual(self.state([READY, OLD[:-2] + ['digest', HOME]]), 'ok')

    def test_projects_with_or_without_retained_experiment_disk(self):
        sid = '1' * 32
        row = [NS, 'exchange-dav-' + sid, '', '1', '1', '1', 'project-build', HOME]
        for retained in (True, False):
            claims = CLAIMS if retained else CLAIMS[:1]
            mode = [NS, STORAGE if retained else '', 'revoked' if retained else '', 'projects-only', sid]
            for rows, status in (
                ([row], 'ok'),
                ([], 'fail'),
                ([row, row], 'fail'),
                ([row, READY], 'fail'),
                ([row[:-2] + ['digest', HOME]], 'fail'),
            ):
                (check,) = observations(claims, rows, 'digest', [mode], 'project-build')
                self.assertEqual(check.status, status)

    def test_explicit_withdrawal_and_exchange_only(self):
        basic = READY[:-2] + ['', '']
        for phase, mode, rows, expected in (
            ('revoked', 'none', [], 'ok'),
            ('ready', 'none', [], 'ok'),
            ('revoked', 'none', [READY], 'fail'),
            ('ready', 'exchange', [basic], 'ok'),
            ('ready', 'exchange', [READY], 'fail'),
            ('ready', 'projects', [basic], 'fail'),
            ('ready', 'projects', [READY], 'ok'),
        ):
            with self.subTest(phase=phase, mode=mode, expected=expected):
                (report,) = observations(
                    CLAIMS, rows, 'digest', [(NS, STORAGE, phase, mode, '')], 'project-build'
                )
                self.assertEqual(report.status, expected)

    def test_missing_wrong_or_duplicate_service(self):
        for rows in (
            [],
            [OLD],
            [READY, READY],
            [READY[:-1] + ['other']],
            [READY[:-2] + ['old', HOME]],
            [READY, OLD[:-2] + ['obsolete', HOME]],
            [READY, OLD[:2] + ['deleting'] + OLD[3:]],
        ):
            self.assertEqual(self.state(rows), 'fail')

    def test_namespace_and_claim_must_belong_to_the_same_account(self):
        other = NS.replace('11111111', 'aaaaaaaa')
        for claims, entry in (
            ([CLAIMS[1]], READY),
            ([CLAIMS[0][:-1] + ['Pending'], CLAIMS[1]], READY),
            ([[other, *row[1:]] for row in CLAIMS], [other, *READY[1:]]),
        ):
            (report,) = observations(claims, [entry], 'digest', MODES, 'project-build')
            self.assertEqual(report.status, 'fail')

    def test_unready_or_retiring_replica_is_not_an_idle_history(self):
        for index, value in ((3, '2'), (4, '0'), (5, '0'), (2, 'terminating')):
            changed = READY.copy()
            changed[index] = value
            self.assertEqual(self.state([changed]), 'fail')
        self.assertEqual(self.state([READY, OLD[:4] + ['1'] + OLD[5:]]), 'fail')

    def test_only_an_exact_zero_instance_template_with_no_pods_is_eligible(self):
        template = {'metadata': {'labels': {'app': 'dav'}}, 'spec': {'volumes': ['old']}}
        deployment = {
            'metadata': {'name': 'dav', 'namespace': NS, 'uid': 'dep'},
            'spec': {'template': {'spec': {'volumes': ['new']}}},
        }
        replica = {
            'metadata': {
                'name': 'dav-abcdef',
                'namespace': NS,
                'generation': 2,
                'uid': 'rs',
                'labels': {'pod-template-hash': 'abcdef'},
                'ownerReferences': [{'kind': 'Deployment', 'controller': True, 'name': 'dav', 'uid': 'dep'}],
            },
            'spec': {'replicas': 0, 'template': copy.deepcopy(template)},
            'status': {'replicas': 0, 'observedGeneration': 2},
        }
        replica['spec']['template']['metadata']['labels']['pod-template-hash'] = 'abcdef'
        self.assertTrue(obsolete(replica, deployment, template, []))
        with self.assertRaisesRegex(SystemExit, 'history still owns a pod'):
            obsolete(replica, deployment, template, [{'metadata': {'ownerReferences': [{'uid': 'rs'}]}}])
        for field in ('status', 'spec'):
            changed = copy.deepcopy(replica)
            changed[field]['replicas'] = 1
            self.assertFalse(obsolete(changed, deployment, template, []))
        for key in ('terminatingReplicas', 'readyReplicas', 'availableReplicas', 'observedGeneration'):
            changed = copy.deepcopy(replica)
            changed['status'][key] = 1
            with self.assertRaisesRegex(SystemExit, 'unverified historical replica'):
                obsolete(changed, deployment, template, [])
        replica['metadata']['ownerReferences'][0]['uid'] = 'another'
        with self.assertRaisesRegex(SystemExit, 'unverified historical replica'):
            obsolete(replica, deployment, template, [])


if __name__ == '__main__':
    unittest.main()

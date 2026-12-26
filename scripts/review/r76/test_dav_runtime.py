"""Synthetic templates and running pods. No account data or cluster access."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from exchange_images import DAV_IMAGE
from lab_health.personal import MANIFEST, personal

NS = 'coder-u-11111111-2222-3333-4444-555555555555'
HOME = 'home-11111111222233334444555555555555'
SID = 'b' * 32
EXPERIMENT = 'exchange-' + SID
RELEASE = json.loads(MANIFEST.read_bytes())
PROJECTS = json.loads(MANIFEST.with_name('projects.json').read_bytes())


class Inventory:
    def __init__(self, mode='projects'):
        project = mode == 'projects-only'
        experiment = mode == 'exchange'
        source = PROJECTS if project else RELEASE
        self.pvc = [[NS, HOME, 'lab-home-longhorn', 'Bound']]
        if not project:
            self.pvc.append([NS, EXPERIMENT, 'lab-exchange-longhorn', 'Bound'])
        self.bindings = [[NS, '', '', mode, SID] if project else [NS, SID, 'ready', mode, '']]
        exe = '' if experiment else source['digest']
        home = '' if experiment else HOME
        disk = '' if project else EXPERIMENT
        self.replicas = [[NS, 'exchange-dav-' + SID, '', '1', '1', '1', exe, home]]
        self.pod = [
            NS,
            SID,
            'Running',
            '',
            'True',
            'dav',
            DAV_IMAGE,
            '' if experiment else '/opt/lab-release/app',
            '' if experiment else 'install-release',
            '' if experiment else source['packed'],
            exe,
            home,
            disk,
            ' '.join(filter(None, [disk, home])),
            '/personal' if home else '',
            '/data' if disk else '',
        ]
        self.pods = [self.pod]

    def rows(self, name, fields, *args):
        if name == 'pods':
            if tuple(args) != ('-A', '-l', 'app=lab-exchange-dav'):
                raise AssertionError('must select personal file pods')
            if len(fields) != len(self.pod) or any(
                'secret' in field.lower() or 'args' in field for field in fields
            ):
                raise AssertionError('must project public binding fields only')
        return {
            'pvc': self.pvc,
            'namespaces': self.bindings,
            'replicasets': self.replicas,
            'pods': self.pods,
        }[name]


class Delivery(unittest.TestCase):
    def check(self, inventory, status):
        (report,) = personal(inventory)
        self.assertEqual(report.status, status, report.detail)
        for value in (NS, SID, HOME, DAV_IMAGE):
            self.assertNotIn(value, report.detail)

    def test_all_three_layouts_and_no_order_assumption(self):
        for mode in ('projects', 'projects-only', 'exchange'):
            env = Inventory(mode)
            env.pod[13] = ' '.join(reversed(env.pod[13].split()))
            self.check(env, 'ok')

    def test_ready_replica_count_cannot_hide_a_missing_or_extra_pod(self):
        env = Inventory()
        for n in (0, 2):
            env.pods = [env.pod] * n
            self.check(env, 'fail')

    def test_right_replica_wrong_actual_release_claim_or_mount(self):
        for index in range(16):
            with self.subTest(index=index):
                env = Inventory()
                env.pod[index] = 'drift'
                self.check(env, 'fail')

    def test_retired_experiment_never_mounted_by_project_service(self):
        env = Inventory('projects-only')
        env.pod[13] += ' ' + EXPERIMENT
        self.check(env, 'fail')

    def test_reject_mixed_or_duplicated_claims_and_membership(self):
        for key in ('pvc', 'bindings'):
            env = Inventory()
            values = getattr(env, key)
            values.extend(values[:1])
            self.check(env, 'fail')

    def test_legacy_binding_still_requires_ready_and_matching_identity(self):
        env = Inventory()
        env.bindings = [[NS, SID, 'ready', '', '']]
        self.check(env, 'ok')
        for binding in (
            [],
            [[NS, SID, 'revoked', '', '']],
            [[NS, '1' * 32, 'ready', '', '']],
            [[NS, SID, 'ready', 'projects', '5' * 32]],
        ):
            env.bindings = binding
            self.check(env, 'fail')

    def test_ignored_rehearsal_namespace_and_missing_second_disk(self):
        env = Inventory()
        env.pvc.append(['restore-test', 'scratch', 'lab-home-longhorn', 'Bound'])
        self.check(env, 'ok')
        other = NS.replace('11111111', 'aaaaaaaa')
        env.bindings.append([other, '3' * 32, 'revoked', 'none', ''])
        self.check(env, 'fail')

    def test_runtime_infrastructure_is_not_a_student_namespace(self):
        env = Inventory()
        env.bindings.append(['lab-gpu-telemetry', '', '', '', ''])
        self.check(env, 'ok')
        env.bindings[-1][1] = SID
        self.check(env, 'fail')
        env = Inventory('exchange')
        env.bindings = [['lab-gpu-telemetry', '', '', '', '']]
        env.pvc = []
        env.replicas = []
        env.pods = []
        self.check(env, 'fail')

    def test_no_cloud_access_configured_is_not_a_delivery_outage(self):
        env = Inventory()
        env.pvc = env.pvc[:1]
        env.bindings = [[NS, '', '', 'none', '']]
        env.pods = []
        env.replicas = []
        self.check(env, 'ok')
        env.bindings = []
        self.check(env, 'fail')

    def test_project_view_cannot_reuse_the_retained_experiment_identity(self):
        env = Inventory('projects-only')
        env.pvc.append([NS, EXPERIMENT, 'lab-exchange-longhorn', 'Bound'])
        env.bindings = [[NS, SID, 'revoked', 'projects-only', SID]]
        self.check(env, 'fail')

    def test_revoked_service_keeps_claim_but_cannot_keep_a_running_pod(self):
        env = Inventory()
        env.bindings = [[NS, SID, 'revoked', 'none', '']]
        env.replicas = []
        self.check(env, 'fail')
        env.pods = []
        self.check(env, 'ok')

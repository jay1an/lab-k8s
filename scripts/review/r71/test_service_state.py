"""Recognize real release combinations from synthetic templates without a cluster."""

import copy
from hashlib import sha256
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from r71 import service_state as pair, template_changes
from releases.graph import EDGES, transition
from r71.versions import CURRENT, ENROLL, FLAG, HARDWARE, MANAGED, STATES, WEB
from r77.mounts import member_mount
from r79.student_access import sync_mount

OWNERS = ['one', 'two', 'three']


def templates(state):
    def service(app, fixed, flags):
        env = {**fixed, **{key: 'true' for key, enabled in flags.items() if enabled}}
        container = dict(env=[dict(name=k, value=v) for k, v in env.items()], volumeMounts=[])
        return {
            'metadata': {'annotations': {'lab.example/binary-sha256': state.binary(app).digest}},
            'spec': dict(containers=[container], volumes=[]),
        }

    owners = ','.join(OWNERS)
    runtime = service('lab-runtime', {
        **({} if state.group_controller else {'LAB_RUNTIME_TRAINING_OWNERS': owners}),
        'LAB_RUNTIME_HOME_GRACE_OWNERS': owners,
    }, {MANAGED: state.manages_students, WEB: state.web})
    api = service('lab-policy', {
        **({} if state.account_training else {'LAB_POLICY_TRAINING_OWNERS': owners}),
        'LAB_POLICY_EXCHANGE_ENABLED': 'true',
        'LAB_POLICY_GPU_REFRESH_INTERVAL': '10',
    }, {FLAG: state.enabled, HARDWARE: state.hardware, ENROLL: state.enrollment})
    if state.academic:
        pair.role_mount(api, True, change=True)
    if state.gpu_overview:
        pair.verification_labels(api, True, change=True)
    if state.mounted_disks:
        pair.disk_release.mount(api, True, change=True)
    if state.members:
        member_mount(api, True, change=True)
    sync_mount(api, state.services, pilot=state.trial, change=True)
    return {'lab-policy': api, 'lab-runtime': runtime}


class ReadServicePair(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(pair, 'OWNER_SCOPE', sha256(','.join(OWNERS).encode()).hexdigest()))

    def test_every_declared_pair_detected_without_mutation(self):
        for name, state in STATES.items():
            with self.subTest(name=name):
                inputs = templates(state)
                previous = copy.deepcopy(inputs)
                self.assertEqual(pair.step(inputs), name)
                self.assertEqual(pair.step(inputs, members=OWNERS), name)
                self.assertEqual(inputs, previous)

    def test_every_published_move_produces_the_exact_target_in_either_direction(self):
        for edge in EDGES:
            for start in edge:
                target, = edge - {start}
                with self.subTest(start=start,target=target):
                    left, right = STATES[start], STATES[target]
                    before = templates(left)
                    service = transition(start,target)
                    candidate = copy.deepcopy(before[service])
                    candidate['metadata']['annotations'][pair.VERSION] = right.binary(service).digest
                    template_changes.apply(candidate,service,left,right,OWNERS)
                    self.assertEqual(pair.step({**before, service: candidate}, members=OWNERS),target)
                    self.assertEqual(before,templates(left))

    def test_gpu_report_labels_are_reversible_and_distinct_from_admission(self):
        current = templates(STATES['r272'])
        api = current[pair.policy]
        old = templates(STATES['r270'])[pair.policy]
        pair.verification_labels(api, False, change=True)
        self.assertEqual(api['spec'], old['spec'])
        with self.assertRaisesRegex(RuntimeError, 'report identity'):
            pair.step(current)
        pair.verification_labels(api, True, change=True)
        self.assertEqual(pair.step(current), 'r272')
        env = api['spec']['containers'][0]['env']
        env.append(dict(name=pair.VERIFICATION_LABELS, value='unexpected'))
        with self.assertRaisesRegex(RuntimeError, 'report identity'):
            pair.step(current)

    def test_disk_projection_must_be_read_only_and_reversible(self):
        api = templates(CURRENT)[pair.policy]
        expected = copy.deepcopy(api)
        pair.disk_release.mount(api, False, change=True)
        pair.disk_release.mount(api, True, change=True)
        # Other mounts can precede this mount during an actual upgrade.
        for spec in (api, expected):
            spec['spec']['volumes'].sort(key=lambda row: row['name'])
            spec['spec']['containers'][0]['volumeMounts'].sort(key=lambda row: row['name'])
        self.assertEqual(api, expected)
        items = api['spec']['containers'][0]['volumeMounts']
        next(row for row in items if row == pair.disk_release.MOUNT)['readOnly'] = False
        with self.assertRaises(ValueError):
            pair.step({**templates(CURRENT), pair.policy: api})

    def test_scopes_are_pinned_even_when_both_services_agree(self):
        inputs = templates(CURRENT)
        with self.assertRaisesRegex(RuntimeError, 'bindings'):
            pair.step(inputs, members=OWNERS[::-1])
        for app in ('lab-policy', 'lab-runtime'):
            inputs = templates(CURRENT)
            if app == 'lab-policy':
                inputs[app]['spec']['containers'][0]['env'].append(dict(name=pair.OWNER_FLAGS[app], value=','.join(OWNERS)))
            for item in inputs[app]['spec']['containers'][0]['env']:
                if item.get('value') == ','.join(OWNERS):
                    item['value'] = 'replaced'
            with self.assertRaisesRegex(RuntimeError, 'scope'):
                pair.step(inputs)

    def test_refuse_unknown_pair_duplicate_setting_and_missing_mount(self):
        inputs = templates(CURRENT)
        inputs['lab-runtime']['metadata']['annotations'][pair.VERSION] = 'changed'
        with self.assertRaisesRegex(RuntimeError, 'unrecognized'):
            pair.step(inputs)
        inputs = templates(CURRENT)
        env = inputs['lab-policy']['spec']['containers'][0]['env']
        env.append(env[0])
        with self.assertRaisesRegex(RuntimeError, 'duplicate'):
            pair.step(inputs)
        inputs = templates(CURRENT)
        inputs['lab-policy']['spec']['volumes'] = []
        with self.assertRaisesRegex(RuntimeError, 'projection'):
            pair.step(inputs)

    def test_read_only_queries_for_the_requested_pair(self):
        data = templates(CURRENT)
        with patch.object(pair, 'current', side_effect=lambda ns, name: data[name]) as get:
            self.assertIs(pair.installed(), CURRENT)
        self.assertEqual([x.args for x in get.call_args_list], [
            ('lab-runtime-system', 'lab-runtime'), ('lab-policy', 'lab-policy'),
        ])


if __name__ == '__main__':
    unittest.main()

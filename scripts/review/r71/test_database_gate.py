"""PostgreSQL production gates, no cluster or credentials."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import yaml

OPS = Path(__file__).resolve().parents[2] / 'operations'
sys.path.insert(0, str(OPS))
from recovery02 import kube, postgres, rollout
from recovery02.readiness import PROBE
from lab_health import cluster


def fixture(enabled=False):
    pg = {
        'name': 'postgres', 'image': postgres.IMAGE,
        'args': ['postgres', '-c', 'max_connections=200', '-c', 'shared_buffers=256MB'],
        'env': [{'name': key, 'valueFrom': {'secretKeyRef': {'name': 'postgres-auth', 'key': key}}}
                for key in ('POSTGRES_USER', 'POSTGRES_PASSWORD')],
    }
    if enabled:
        pg['readinessProbe'] = copy.deepcopy(PROBE)
    runtime = {
        'nodeSelector': {'kubernetes.io/hostname': kube.NODE},
        'containers': [pg],
        'volumes': [{'name': name, 'persistentVolumeClaim': {'claimName': value}}
                    for name, value in rollout.CLAIMS.items()],
    }
    return {
        'metadata': {'uid': 'db-uid', 'generation': 21, 'resourceVersion': '233'},
        'spec': {'template': {'spec': runtime}},
        'status': dict(observedGeneration=21, updateRevision='original', currentRevision='original',
                       replicas=1, readyReplicas=1, availableReplicas=1, updatedReplicas=1),
    }


def live_pod(enabled, revision='original'):
    return {
        'metadata': {'uid': 'new-pod', 'resourceVersion': '535',
                     'ownerReferences': [{'controller': True, 'uid': 'db-uid'}],
                     'labels': {'controller-revision-hash': revision}},
        'spec': dict(fixture(enabled)['spec']['template']['spec'], nodeName=kube.NODE),
        'status': {'phase': 'Running', 'conditions': [{'type': 'Ready', 'status': 'False'}]},
    }


class DatabaseGate(unittest.TestCase):
    def test_base_yaml_is_exact_probe_with_no_forced_restart(self):
        path = kube.ROOT / 'deploy/platform/new-pilot/postgres-candidate.yaml'
        manifest, = [item for item in yaml.safe_load_all(path.read_text()) if item and item['kind'] == 'StatefulSet']
        pg, = manifest['spec']['template']['spec']['containers']
        self.assertEqual(pg['readinessProbe'], PROBE)
        self.assertNotIn('livenessProbe', pg)
        self.assertNotIn('startupProbe', pg)
        self.assertNotIn('pg_isready', PROBE['exec']['command'][2])

    def test_only_positive_query_is_ready(self):
        script = PROBE['exec']['command'][2]
        self.assertIn('pg_is_in_recovery()', script)
        self.assertIn('transaction_read_only', script)
        self.assertIn('-h 127.0.0.1', script)
        for value, status, ready in [('t', 0, True), ('t', 1, False), ('f', 0, False), ('', 0, False)]:
            source = 'psql() { echo "$answer"; return "$rc"; }\n' + script
            result = subprocess.run(['/bin/sh', '-c', source], capture_output=True,
                                    env={'answer': value, 'rc': str(status), 'POSTGRES_USER': 'local'})
            self.assertEqual(result.returncode == 0, ready)
            self.assertFalse(result.stdout or result.stderr)

    def test_patch_is_conditional_and_idempotent(self):
        before, after = fixture(), fixture(True)
        ops = rollout.plan(before, True)
        self.assertEqual(ops[:2], [
            {'op': 'test', 'path': '/metadata/uid', 'value': 'db-uid'},
            {'op': 'test', 'path': '/metadata/resourceVersion', 'value': '233'},
        ])
        self.assertEqual(ops[2:], [{'op': 'add', 'path': rollout.PROBE_PATH, 'value': PROBE}])
        self.assertEqual(rollout.plan(before, False), [])
        self.assertEqual(rollout.plan(after, True), [])
        self.assertEqual(rollout.plan(after, False)[-1], {'op': 'remove', 'path': rollout.PROBE_PATH})
        with patch.object(kube, 'run', return_value=json.dumps(after).encode()) as api:
            self.assertEqual(rollout.patch(before, True, dry=True), after)
            self.assertIn('--dry-run=server', api.call_args.args)
            self.assertEqual(api.call_args.kwargs['data'], ops)
        self.assertEqual(before, fixture())

    def test_reject_unapproved_container_mount_or_probe(self):
        for change in ({'readinessProbe': {'exec': {'command': ['true']}}},
                       {'image': 'other'}, {'command': ['sleep']}, {'livenessProbe': {'tcpSocket': {}}}):
            db = fixture()
            db['spec']['template']['spec']['containers'][0].update(change)
            with self.assertRaises(kube.GuardError):
                rollout.plan(db, True)
        db = fixture()
        db['spec']['template']['spec']['volumes'][0]['persistentVolumeClaim']['claimName'] = 'other'
        with self.assertRaises(kube.GuardError):
            rollout.plan(db, True)

    def test_wait_for_service_propagation(self):
        db = fixture(True)
        with (patch.object(kube, 'get', return_value=db), patch.object(rollout, 'runner', return_value=live_pod(True)),
              patch.object(kube, 'ready_endpoint', side_effect=[None, False, True]),
              patch.object(rollout, 'verify_sql') as sql, patch.object(kube.time, 'sleep') as sleep):
            rollout.wait_changed(db, 'old-pod')
            sql.assert_called_once()
            self.assertEqual(sleep.call_count, 2)

    def test_retire_only_a_confirmed_blocked_rejected_revision(self):
        old = fixture()
        current = copy.deepcopy(old)
        current['status']['readyReplicas'] = 0
        for revision, endpoint, expected in [('bad', None, False), ('bad', True, False),
                                             ('original', False, False), ('bad', False, True)]:
            with (patch.object(rollout, 'inspect', return_value=current),
                  patch.object(rollout, 'runner', return_value=live_pod(True, revision)),
                  patch.object(kube, 'ready_endpoint', return_value=endpoint), patch.object(kube, 'run') as client):
                rollout.retire_stuck_pod(old, 'bad')
                self.assertEqual(client.called, expected)
                if expected:
                    self.assertEqual(client.call_args.kwargs['data']['preconditions'],
                                     {'uid': 'new-pod', 'resourceVersion': '535'})

    def test_rollback_rejects_concurrent_change(self):
        after = fixture(True)
        after['metadata']['generation'] += 2
        with (patch.object(rollout, 'inspect', return_value=after), patch.object(rollout, 'patch') as change,
              self.assertRaises(kube.GuardError)):
            rollout.undo_failed_check(fixture())
        change.assert_not_called()

    def test_empty_endpoint_during_replacement(self):
        with patch.object(kube, 'get', return_value={'items': [{'endpoints': None}]}):
            self.assertIsNone(kube.ready_endpoint('ns', 'db', 'uid'))

    def test_endpoint_identity_and_termination(self):
        end = {'targetRef': {'uid': 'expected'}, 'conditions': {'ready': True}}
        item = {'ports': [{'port': 5432, 'protocol': 'TCP'}], 'endpoints': [end]}
        with patch.object(kube, 'get', return_value={'items': [item]}):
            self.assertTrue(kube.ready_endpoint('ns', 'db', 'expected'))
            end['conditions']['terminating'] = True
            self.assertFalse(kube.ready_endpoint('ns', 'db', 'expected'))
            with self.assertRaises(kube.GuardError):
                kube.ready_endpoint('ns', 'db', 'wrong')

    def test_doctor_requires_both_probes_and_the_current_endpoint(self):
        for probe, bypass, uid, port, ready in [
            (PROBE, False, 'current', 5432, True),
            (None, False, 'current', 5432, False),
            (PROBE, True, 'current', 5432, False),
            (PROBE, False, 'stale', 5432, False),
            (PROBE, False, 'current', 5433, False),
        ]:
            client = Mock()
            service = {'selector': {'app.kubernetes.io/name': 'postgres'}, 'publishNotReadyAddresses': bypass,
                       'type': 'ClusterIP', 'clusterIP': '192.0.2.10',
                       'ports': [{'port': 5432, 'protocol': 'TCP', 'targetPort': 5432}]}
            client.get.side_effect = [json.dumps(PROBE), json.dumps(probe) + '\ttrue\tcurrent', {'spec': service}]
            item = {'metadata': {'namespace': 'lab-candidate-r8', 'labels': {'kubernetes.io/service-name': 'postgres'}},
                    'ports': [{'port': port, 'protocol': 'TCP'}],
                    'endpoints': [{'targetRef': {'uid': uid}, 'conditions': {'ready': True}}]}
            result, = cluster.database(client, [item, {'metadata': {'namespace': 'elsewhere'}}])
            self.assertEqual(result.status == 'ok', ready)
            self.assertEqual(client.get.call_count, 3)

    def test_unknown_ready_does_not_prove_an_unhealthy_pod(self):
        item = {'endpoints': [{'targetRef': {'uid': 'new-pod'}}], 'ports': [{'port': 5432, 'protocol': 'TCP'}]}
        with patch.object(kube, 'get', return_value={'items': [item]}):
            self.assertIsNone(kube.ready_endpoint('ns', 'db', 'new-pod'))
        with patch.object(kube, 'get', return_value={'items': [item, item]}), self.assertRaises(kube.GuardError):
            kube.ready_endpoint('ns', 'db', 'new-pod')


if __name__ == '__main__':
    unittest.main()

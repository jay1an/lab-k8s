"""Exercise the real namespace policy and role manifests without a Kubernetes context."""

from contextlib import ExitStack
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations/r79'))
import student_training as training
import student_control as control
import student_objects
from training_scope import TAG


def job():
    owner = str(uuid4())
    return SimpleNamespace(
        owner=owner,
        ns='coder-u-' + owner,
        training=True,
        report=Mock(),
        task=dict(enrolled=True, home_ready=True, active=True),
        observed={'training': False},
    )


class TrainingDelivery(unittest.TestCase):
    def setUp(self):
        self.resources = {}
        self.a, self.b = job(), job()
        self.blocked = self.fail = False
        stack = ExitStack()
        self.addCleanup(stack.close)
        ca = b'-----BEGIN CERTIFICATE-----\nfixture\n-----END CERTIFICATE-----\n'
        for module, attribute, value in (
            (control, 'kube', Mock(side_effect=AssertionError('unexpected cluster call'))),
            (student_objects, 'kube', self.delete),
            (training, 'namespace', self.namespace),
            (training, 'get', self.get),
            (training.scope, 'k', self.call),
            (training.scope, 'CA', Mock(read_bytes=Mock(return_value=ca))),
            (training.scope, 'CA_SHA', hashlib.sha256(ca).hexdigest()),
        ):
            stack.enter_context(patch.object(module, attribute, value))

    def namespace(self, owner, **options):
        return dict(
            metadata=dict(
                labels={
                    'lab.example/owner-id': owner,
                    'lab.example/managed-by': 'lab-runtime',
                    'pod-security.kubernetes.io/enforce': 'restricted',
                }
            )
        )

    def get(self, kind, name, ns, **options):
        return deepcopy(self.resources.get((kind.lower(), name, ns)))

    def call(self, *args, obj=None):
        if args[0] == 'create':
            target = deepcopy(obj)
            meta = target['metadata']
            key = target['kind'].lower(), meta['name'], meta.get('namespace')
            self.assertNotIn(key, self.resources)
            meta.update(uid=str(uuid4()), resourceVersion='5')
            if '--dry-run=none' in args:
                self.resources[key] = target
                if self.fail and target['kind'] == 'Role':
                    self.fail = False
                    raise TimeoutError()
            return json.dumps(target)
        ns = args[1] if args[0] == '-n' else None
        kind, name = args[args.index('get') + 1 :][:2]
        if kind == 'namespace':
            return json.dumps(self.namespace(name.removeprefix('coder-u-')))
        if kind == 'netpol':
            return json.dumps(
                dict(
                    spec=dict(
                        podSelector={},
                        policyTypes=['Ingress', 'Egress'],
                        ingress=[{}] if self.blocked else [],
                    )
                )
            )
        item = self.get(kind, name, ns)
        return json.dumps(item) if item else ''

    def delete(self, command, path, *args, data):
        self.assertEqual(command, 'delete')
        ns, resource, name = path.split('/')[-3:]
        self.assertEqual(resource, 'rolebindings')
        key = ('rolebinding', name, ns)
        meta = self.resources[key]['metadata']
        self.assertEqual(json.loads(data)['preconditions'], dict(uid=meta['uid'], resourceVersion='5'))
        del self.resources[key]

    def test_interrupted_grant_another_owner_retry_and_withdraw(self):
        self.fail = True
        with self.assertRaises(TimeoutError):
            training.install(self.a)
        self.assertFalse(self.a.observed['training'])
        self.assertIsNone(self.get('rolebinding', TAG, self.a.ns))
        training.install(self.b)
        other = self.get('rolebinding', TAG, self.b.ns)
        self.assertEqual(
            other['subjects'],
            [dict(kind='ServiceAccount', name='lab-runtime', namespace='lab-runtime-system')],
        )
        training.install(self.a)
        training.install(self.a)
        self.assertTrue(self.a.observed['training'])
        training.withdraw(self.a)
        training.withdraw(self.a)
        self.assertFalse(self.a.observed['training'])
        self.assertIsNone(self.get('rolebinding', TAG, self.a.ns))
        self.assertEqual(self.get('rolebinding', TAG, self.b.ns), other)

    def test_network_or_principal_drift_stops_access_change(self):
        self.blocked = True
        with self.assertRaisesRegex(RuntimeError, 'network isolation'):
            training.install(self.a)
        self.assertFalse(self.resources)
        self.blocked = False
        training.install(self.a)
        key = ('rolebinding', TAG, self.a.ns)
        self.resources[key]['subjects'][0]['name'] = 'different-runtime'
        with self.assertRaisesRegex(RuntimeError, 'drift'):
            training.install(self.a)
        with self.assertRaises(control.Guard):
            training.withdraw(self.a)
        self.assertIn(key, self.resources)

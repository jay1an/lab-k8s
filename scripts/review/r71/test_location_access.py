"""Home locations require only list of Longhorn replicas in their namespace."""

import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from r71 import location_access as access


class GrantTest(unittest.TestCase):
    def setUp(self):
        self.live = {}
        self.actions = []
        self.bindings = []

    def ensure(self, action, namespace='lab-runtime-system', account='lab-runtime'):
        access.ensure(self.command, action, namespace, dict(spec=dict(serviceAccountName=account)))

    def test_only_the_known_runtime_can_receive_the_grant(self):
        with self.assertRaises(ValueError):
            self.ensure('stage', namespace='default')
        with self.assertRaises(ValueError):
            self.ensure('stage', account='other')
        self.assertFalse(self.actions)

    def command(self, *args, obj=None):
        self.assertIn('--request-timeout=8s', args)
        self.assertEqual(args[args.index('-n') + 1], 'longhorn-system')
        if args[0] == 'get':
            if args[1] == 'rolebindings':
                rows = self.bindings + ([self.live['rolebinding']] if 'rolebinding' in self.live else [])
                return json.dumps(dict(metadata={}, items=rows))
            self.assertEqual(args[2], 'lab-runtime-home-locations')
            return json.dumps(self.live[args[1]]) if args[1] in self.live else ''
        self.assertEqual(args[0], 'create')
        kind = obj['kind'].lower()
        dry = '--dry-run=server' in args
        self.actions.append((kind, dry))
        self.assertNotIn(kind, self.live)
        result = copy.deepcopy(obj)
        result['metadata']['uid'] = 'issued'
        if not dry:
            self.live[kind] = result
        return json.dumps(result)

    def test_preview_grant_and_repeat(self):
        self.ensure('check')
        self.assertEqual(self.actions, [('role', True), ('rolebinding', True)])
        self.assertFalse(self.live)
        for action in ('release', 'verify'):
            with self.assertRaises(ValueError):
                self.ensure(action)
        self.ensure('stage')
        self.assertEqual(self.live['role']['rules'], [
            dict(apiGroups=['longhorn.io'], resources=['replicas'], verbs=['list'])])
        self.assertEqual(self.live['rolebinding']['subjects'], [
            dict(kind='ServiceAccount', namespace='lab-runtime-system', name='lab-runtime')])
        self.assertEqual(self.live['rolebinding']['roleRef'],
                         dict(kind='Role', name='lab-runtime-home-locations', apiGroup='rbac.authorization.k8s.io'))
        self.actions.clear()
        for action in ('check', 'stage', 'release', 'verify'):
            self.ensure(action)
        self.assertFalse(self.actions)

    def test_cannot_activate_existing_grant_for_another_subject(self):
        _, other = access.manifests()
        other['metadata']['name'] = 'unrelated'
        other['subjects'][0]['name'] = 'someone-else'
        self.bindings = [other]
        with self.assertRaises(ValueError):
            self.ensure('stage')
        self.assertFalse(self.actions)

    def test_reject_conflicts_without_repairing_them(self):
        self.ensure('stage')
        self.actions.clear()
        for kind, key, value in (
            ('role', 'rules', [dict(apiGroups=['longhorn.io'], resources=['replicas'], verbs=['list', 'get'])]),
            ('rolebinding', 'subjects', []),
            ('rolebinding', 'roleRef', dict(name='lab-runtime', kind='ClusterRole')),
            ('role', 'metadata', dict(name=access.NAME, namespace=access.NAMESPACE, labels={})),
        ):
            with self.subTest(kind=kind, key=key):
                previous = self.live[kind][key]
                self.live[kind][key] = value
                with self.assertRaises(ValueError):
                    self.ensure('stage')
                self.live[kind][key] = previous
        self.assertFalse(self.actions)


if __name__ == '__main__':
    unittest.main()

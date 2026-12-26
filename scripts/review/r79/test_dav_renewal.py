"""Two-phase DAV renewal with synthetic Kubernetes, pod, key and trust changes."""

from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations/r79'))
import dav_service as api
import dav_rotation as rotation
from dav_rotation import Rotation, dav, dav_tls
from student_control import Guard
import student_objects
import renew_dav
import worker


class Interrupted(BaseException):
    pass


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.target = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        dav.journal(self.target).parent.mkdir(mode=0o700, parents=True)
        self.endpoint = e = dav.Endpoint('coder-u-' + str(uuid4()), '2' * 32, '1')
        self.folder = self.target / 'r50-legacy' / 'dav-tls'
        self.folder.parent.mkdir()
        self.old = dav_tls.issue(e.sid, e.namespace)
        dav_tls.initialize(self.folder, self.old)
        self.original = {key: value.decode() for key, value in self.old.items()}
        self.secret = api.identity(e, self.original, {})
        self.active = self.original
        self.issuer = self.original['ca.pem']
        self.fresh = None
        self.at = int(time.time()) + 70 * 86400
        self.fail = None
        self.writes = []
        self.busy = False
        self.service = api.Service(None)
        self.ids = {key: str(uuid4()) for key in ('svc', 'deployment', 'pod', 'rs', 'secret')}
        self.live = [e]
        for module, name, method in (
            (api, 'get', self.get),
            (api, 'kube', self.kube),
            (student_objects, 'kube', self.kube),
            (api, 'authority', self.authority),
            (dav, 'connections', self.connections),
            (dav, 'active_endpoints', lambda _: iter(self.live)),
        ):
            self.stack.enter_context(patch.object(module, name, method))

    def get(self, kind, name=None, ns=None, *, optional=False, selector=None):
        e = self.endpoint
        self.assertEqual(ns, e.namespace)
        rs_name = e.name + '-b1a5ce'
        match = api.selector(e)
        labels = dict(match, **{'lab.example/exchange-generation': '1'})
        pod = dict(
            containers=[dict(name='dav', image=api.IMAGE)],
            volumes=[dict(name='tls', secret=dict(secretName=api.secret_name(e)))],
        )

        def meta(k, n):
            return dict(name=n, namespace=ns, uid=self.ids[k], resourceVersion='23')

        def owner(k, n):
            return [
                dict(
                    kind=k, name=n, uid=self.ids['rs' if k == 'ReplicaSet' else k.lower()], controller=True
                )
            ]

        if kind == 'secret':
            self.assertEqual(name, api.secret_name(e))
            if self.secret is None:
                self.assertTrue(optional)
                return None
            live = deepcopy(self.secret)
            live['metadata'].update(meta(kind, name))
            return live
        if kind == 'pods':
            self.assertEqual(selector, 'app=lab-exchange-dav,lab.example/storage-id=' + e.sid)
            md = meta('pod', rs_name + '-b34ab')
            md.update(labels=labels, ownerReferences=owner('ReplicaSet', rs_name))
            status = dict(podIP='172.20.10.11', conditions=[dict(type='Ready', status='True')])
            return dict(items=[dict(metadata=md, spec=pod, status=status)])
        if kind == 'rs':
            self.assertEqual(name, rs_name)
            md = meta(kind, name)
            md.update(ownerReferences=owner('Deployment', e.name))
            return dict(metadata=md)
        self.assertEqual(name, e.name)
        if kind == 'svc':
            return dict(metadata=meta(kind, name), spec=dict(clusterIP='172.21.2.4', selector=match))
        self.assertEqual(kind, 'deployment')
        template = dict(spec=pod, metadata=dict(labels=labels))
        spec = dict(
            strategy=dict(type='Recreate'), replicas=1, template=template, selector=dict(matchLabels=match)
        )
        return dict(
            metadata=dict(meta(kind, name), generation=3), spec=spec, status=dict(observedGeneration=3)
        )

    def connections(self, cluster, endpoints):
        for e in endpoints:
            self.assertEqual(e, self.endpoint)
            yield rotation.verify_pair(e, self.active) if self.active['ca.pem'] == self.issuer else None

    def wrote(self, step):
        self.writes.append(step)
        if step == self.fail:
            self.fail = None
            raise Interrupted()

    def authority(self, endpoint, old, desired):
        self.assertEqual(endpoint, self.endpoint)
        self.assertIn(self.issuer, (old['ca.pem'], desired['ca.pem']))
        if old != desired:
            self.issuer = desired['ca.pem']
            self.wrote('authority')

    def kube(self, *args, data=None, **unused):
        if 'rollout' in args:
            return b''
        if args[0] == 'exec':
            self.assertEqual(json.loads(data), ['172.21.2.4', '172.20.10.11'])
            return b'1' if self.busy else b'0'
        if args[0] == 'create':
            self.assertIsNone(self.secret)
            self.secret = json.loads(data)
            self.assertEqual(set(self.secret['data']), {'tls.key', 'tls.crt'})
            self.ids['secret'] = str(uuid4())
            self.wrote('create')
            return b''
        self.assertEqual(args[0], 'delete')
        _, resource, name = args[1].rsplit('/', 2)
        self.assertIn(resource, ('secrets', 'pods'))
        self.assertEqual(
            json.loads(data)['preconditions'], dict(uid=self.ids[resource[:-1]], resourceVersion='23')
        )
        if resource == 'secrets':
            self.assertEqual(name, api.secret_name(self.endpoint))
            self.secret = None
            self.wrote('remove')
        else:
            self.assertEqual(name, self.endpoint.name + '-b1a5ce-b34ab')
            self.active = (
                self.original if self.secret['data'] == api.tls_data(self.original) else self.fresh
            )
            self.ids['pod'] = str(uuid4())
            self.wrote('restart')
        return b''

    def start(self):
        operation = Rotation.begin(self.endpoint, self.service, self.target, at=self.at)
        self.fresh = operation.replacement
        self.assertFalse(self.writes)
        self.assertTrue(dav.journal(self.target).is_file())
        return operation

    def final(self, expected):
        self.assertEqual(self.issuer, expected['ca.pem'])
        self.assertEqual(self.active, expected)
        self.assertEqual(self.secret['data'], api.tls_data(expected))
        self.assertEqual({f.name: f.read_text() for f in self.folder.iterdir()}, expected)
        self.assertFalse(dav.journal(self.target).exists())

    def test_not_due_or_busy_does_not_issue(self):
        self.assertIsNone(renew_dav.plan(None, self.target, int(time.time())))
        with self.assertRaises(Guard):
            Rotation.begin(self.endpoint, self.service, self.target)
        self.assertEqual(renew_dav.plan(None, self.target, self.at), self.endpoint)
        self.busy = True
        with self.assertRaises(Guard):
            self.start()
        self.assertFalse(self.writes)
        self.final(self.original)

    def test_pending_skips_only_the_affected_owner(self):
        self.start()
        self.assertEqual(next(dav.certificates(None, target=self.target)).status, 'fail')
        with patch.object(worker, 'CONTROL') as fake:
            fake.__truediv__.return_value = self.target
            with patch.object(worker.identity, 'Directory', side_effect=Interrupted()):
                job = SimpleNamespace(
                    task={}, owner=self.endpoint.namespace[8:], ns=self.endpoint.namespace
                )
                with self.assertRaises(Guard) as caught:
                    worker.reconcile(job)
                self.assertTrue(caught.exception.retry)
                job.owner = str(uuid4())
                job.ns = 'coder-u-' + job.owner
                with self.assertRaises(Interrupted):
                    worker.reconcile(job)

    def test_binding_changed_and_then_returned(self):
        operation = self.start()
        self.live = []
        with self.assertRaises(Guard):
            operation.reconcile(self.service, self.target)
        self.live = [self.endpoint]
        self.ids['deployment'] = str(uuid4())
        with self.assertRaises(Guard):
            operation.reconcile(self.service, self.target)
        self.assertFalse(self.writes)

    def test_unexpected_material_never_replaced(self):
        operation = self.start()
        key = self.folder / 'tls.key'
        key.write_bytes(b'not the original')
        with self.assertRaises(Guard):
            operation.reconcile(self.service, self.target)
        key.write_bytes(self.old['tls.key'])
        self.secret['data']['tls.key'] = 'different'
        with self.assertRaises(Guard):
            operation.reconcile(self.service, self.target)
        self.assertFalse(self.writes)

    def test_interrupted_local_commit_keeps_the_original_available(self):
        operation = self.start()
        with patch.object(rotation, 'save', side_effect=Interrupted()):
            with self.assertRaises(Interrupted):
                operation.reconcile(self.service, self.target)
        (self.folder / 'ca.pem').write_text(self.fresh['ca.pem'])
        Rotation.load(self.target).reconcile(self.service, self.target, rollback=True)
        self.final(self.original)

    def interrupted(self, when, rollback=False):
        operation = self.start()
        self.fail = when
        with self.assertRaises(Interrupted):
            operation.reconcile(self.service, self.target)
        with self.assertRaises(Guard):
            self.start()
        Rotation.load(self.target).reconcile(self.service, self.target, rollback=rollback)
        self.final(self.original if rollback else self.fresh)

    def test_loss_after_delete(self):
        self.interrupted('remove')

    def test_rollback_after_creation(self):
        self.interrupted('create', rollback=True)

    def test_loss_after_trust_change(self):
        self.interrupted('authority')

    def test_resume_does_not_restart_twice(self):
        self.interrupted('restart')
        self.assertEqual(self.writes.count('restart'), 1)

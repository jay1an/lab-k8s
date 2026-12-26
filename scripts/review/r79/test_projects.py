"""Synthetic owner-scoped API. No cluster, administrator token or user files."""

from contextlib import ExitStack
from copy import deepcopy
import base64
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import uuid

HERE = Path(__file__).resolve().parents[2] / 'operations/r79'
sys.path.insert(0, str(HERE))
import student_cloud as cloud
import student_control as control
import student_objects as objects
import student_projects as projects
import worker


def ident():
    return str(uuid.uuid4())


class ProjectFlow(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        temp = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        (temp / 'private').mkdir(mode=0o700)
        self.stack.enter_context(patch.object(projects, 'STATE', temp))
        self.items = {}
        self.opened = set()
        self.calls = []
        self.fail_next = ''
        self.blocking = False
        self.created = []
        for mod in (projects, objects):
            self.stack.enter_context(patch.object(mod, 'kube', self.kube))
            self.stack.enter_context(patch.object(mod, 'get', self.get))
        for key, value in [('namespace', self.namespace), ('bundle', Mock()), ('retained', Mock())]:
            self.stack.enter_context(patch.object(projects, key, value))
        self.stack.enter_context(patch.object(cloud.subprocess, 'run', self.cloud))
        self.stack.enter_context(patch.object(projects.time, 'sleep', lambda _: None))
        self.job = self.make_job()

    def make_job(self):
        view = dict(id=uuid.uuid4().hex, volume='pvc-' + ident(), uid=211760)

        def post(endpoint, **body):
            if endpoint == 'projects':
                self.calls.append(body['action'])
                if body['action'] == 'close':
                    self.assertEqual(body['view_id'], view['id'])
                    return dict(view=None)
                return dict(view=view)
            return dict(ok=True, binding=None)

        return control.Job(
            post,
            dict(
                id=ident(),
                username='student',
                actor=ident(),
                lease=ident(),
                revision=1,
                idp_id=ident(),
                coder_user_id=ident(),
                stage='queued',
                active=True,
                enrolled=True,
                home_ready=True,
                busy=False,
                storage_busy=False,
                uid=view['uid'],
                volume=view['volume'],
                settings=dict(gpus=0, exchange=False, projects=True),
                observed=dict(training=False, exchange=False, projects=False),
            ),
        )

    def namespace(self, owner):
        job = self.job
        self.assertEqual(job.owner, owner)
        a = {'lab.example/home-ready': 'true', 'lab.example/home-claim': 'home-' + owner.replace('-', '')}
        if view := job.task.get('project_view'):
            a.update(
                {
                    'lab.example/project-view-id': view['id'],
                    'lab.example/project-view-uid': str(view['uid']),
                    'lab.example/project-view-volume': view['volume'],
                }
            )
        return dict(
            metadata=dict(annotations=a, labels={'pod-security.kubernetes.io/enforce': 'restricted'})
        )

    def cloud(self, args, input, **kw):
        self.assertEqual(args[-2], '-r')
        action, user, mount, sid, host, password, ca = json.loads(input)
        self.calls.append(action)
        self.assertIsNone(mount)
        self.assertTrue(host.startswith('https://exchange-dav-' + sid + '.'))
        if action == 'enable':
            self.assertEqual(len(password), 64)
            self.assertIn('BEGIN CERTIFICATE', ca)
            self.opened.add((user, sid))
        if action == 'off':
            self.opened.discard((user, sid))
        if action == self.fail_next:
            self.fail_next = ''
            return Mock(returncode=19)
        return Mock(stdout=b'active' if (user, sid) in self.opened else b'off', returncode=0)

    def get(self, kind, name=None, ns=None, **kw):
        if kind == 'pods':
            pods = []
            for (k, n, space), dep in self.items.items():
                if space == ns and k == 'Deployment':
                    pod = deepcopy(dep['spec']['template'])
                    pod['metadata']['namespace'] = ns
                    pod['status'] = dict(podIP='127.0.0.1', conditions=[dict(type='Ready', status='True')])
                    pods.append(pod)
            return dict(items=pods)
        return deepcopy(self.items.get((kind.capitalize() if kind.islower() else kind, name, ns)))

    def kube(self, *args, data=None, **kw):
        self.assertNotIn('pvc', args)
        if 'rollout' in args:
            return b''
        if 'exec' in args:
            return b'1' if self.blocking else b'0'
        body = json.loads(data)
        if 'create' in args:
            kind = body['kind']
            self.assertIn(kind, objects.RESOURCE)
            meta = body['metadata']
            key = kind, meta['name'], meta['namespace']
            if kind == 'Deployment':
                self.assertIn('--as', args)
                spec = body['spec']['template']['spec']
                self.assertEqual(
                    [v['name'] for v in spec['volumes']],
                    ['auth', 'tls', 'release-parts', 'release-bin', 'personal'],
                )
                self.assertEqual(spec['containers'][0]['args'][1:3], ['--projects-only', '--data-dir='])
                self.assertEqual(spec['securityContext']['runAsUser'], self.job.task['uid'])
            if '--dry-run=server' in args:
                return b''
            self.assertNotIn(key, self.items)
            self.created.append(key)
            meta.update(uid=ident(), resourceVersion='1')
            if kind == 'Service':
                body['spec']['clusterIP'] = '127.0.0.2'
            if kind == 'Secret' and 'auth.json' in body['data']:
                auth = json.loads(base64.b64decode(body['data']['auth.json']))
                self.assertNotIn('password', auth)
            self.items[key] = body
        else:
            self.assertIn('delete', args)
            (path,) = [part for part in args if part.startswith('--raw=')]
            for key, value in list(self.items.items()):
                kind, name, ns = key
                group, collection = objects.RESOURCE[kind]
                if path == f'--raw=/{group}/namespaces/{ns}/{collection}/{name}':
                    if kind == 'Deployment':
                        self.assertIn('--as', args)
                    self.assertEqual(value['metadata']['uid'], body['preconditions']['uid'])
                    del self.items[key]
                    return b''
            self.fail('unexpected delete target')
        return b''

    def test_failed_refresh_reuses_binding_then_revokes_in_order(self):
        self.fail_next = 'refresh'
        with self.assertRaises(control.Guard) as ctx:
            projects.grant(self.job)
        self.assertTrue(ctx.exception.retry)
        self.assertFalse(self.job.observed['projects'])
        created = list(self.created)
        projects.grant(self.job)
        self.assertEqual(self.created, created)
        self.assertTrue(self.job.observed['projects'])
        self.assertFalse(self.job.observed['exchange'])
        self.assertFalse(any(k.startswith('Role') for k, _, _ in self.items))
        self.blocking = True
        with self.assertRaises(control.Guard) as ctx:
            projects.withdraw(self.job)
        self.assertTrue(ctx.exception.retry)
        self.assertFalse(self.opened)
        self.assertNotIn('close', self.calls)
        self.blocking = False
        projects.withdraw(self.job)
        self.assertEqual(self.calls[-2:], ['off', 'close'])
        self.assertFalse(self.items)
        self.assertFalse(list((projects.STATE / 'private').iterdir()))

    def test_two_students_do_not_share_an_endpoint_or_secret(self):
        projects.grant(self.job)
        first = self.job
        before = deepcopy(self.items)
        self.job = self.make_job()
        projects.grant(self.job)
        self.assertEqual(len(self.opened), 2)
        projects.withdraw(self.job)
        self.assertEqual(self.items, before)
        self.job = first
        projects.withdraw(first)
        self.assertFalse(self.items)

    def test_reject_wrong_volume_and_changed_service(self):
        projects.grant(self.job)
        task = self.job.task
        original = task['volume']
        task['volume'] = 'pvc-' + ident()
        with self.assertRaises(control.Guard):
            projects.withdraw(self.job)
        self.assertTrue(self.opened)
        task['volume'] = original
        (dep,) = [item for (kind, _, _), item in self.items.items() if kind == 'Deployment']
        dep['spec']['template']['spec']['hostPID'] = True
        with self.assertRaises(control.Guard):
            projects.withdraw(self.job)
        self.assertTrue(self.items)
        self.assertNotIn('close', self.calls)

    def test_switch_before_allocating_or_reenabling_an_experiment_disk(self):
        with (
            patch.object(worker, 'identity'),
            patch.object(worker, 'disks') as disks,
            patch.object(worker, 'training'),
            patch.object(worker, 'cloud') as cloud,
        ):
            cloud.reconcile.return_value = 'active'
            worker.reconcile(self.job)
            disks.grant.assert_not_called()
            self.assertTrue(self.job.observed['projects'])
            self.job.finished = False
            self.job.settings.update(exchange=True)
            disks.grant.side_effect = lambda *_: self.assertFalse(self.items or self.opened)
            worker.reconcile(self.job)
            disks.grant.assert_called_once()
            self.assertNotIn('project_view', self.job.task)

    def test_unregistered_home_or_cloud_does_not_publish(self):
        with (
            patch.object(worker, 'identity'),
            patch.object(worker, 'disks'),
            patch.object(worker, 'training'),
            patch.object(worker, 'cloud') as cloud,
        ):
            cloud.reconcile.return_value = 'absent'
            for ready, expected in [(False, 'disk'), (True, 'cloud')]:
                job = self.make_job()
                job.task['home_ready'] = ready
                worker.reconcile(job)
                self.assertEqual(job.stage, expected)
                self.assertFalse(self.items or self.opened)


if __name__ == '__main__':
    unittest.main()

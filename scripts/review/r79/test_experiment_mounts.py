"""Alternate two full DAV grants against fake transports and real mount plans."""

from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

OPS = Path(__file__).resolve().parents[2] / 'operations'
sys.path[:0] = [str(OPS / 'r79'), str(OPS.parents[1] / 'deploy/coder-candidate/r50/cloud/tests')]
from dav_occ import FakeOcc
from test_exchange_owner import student
import experiment_cloud as cloud
import experiment_dav as dav
import student_control as control
import student_disks as disks
import student_mounts as mounts
import student_objects as objects


class ExperimentMountTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(
            patch.object(control, 'kube', side_effect=AssertionError('unexpected cluster call'))
        )
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.items, self.active, self.certs = {}, {}, set()
        self.occ = FakeOcc()
        self.busy = False
        self.fail = None
        self.volumes = {}
        self.created = []
        self.revoked = []
        for module in (dav, objects, mounts):
            stack.enter_context(patch.object(module, 'get', self.get))
        for module in (objects, mounts):
            stack.enter_context(patch.object(module, 'kube', self.kube))
        for module, attr, method in (
            (mounts, 'checked_controller', Mock()),
            (mounts, 'idle', Mock()),
            (mounts.experiment_backup, 'policy', Mock()),
            (mounts.time, 'sleep', Mock()),
            (mounts.dav_artifact, 'packaged', Mock()),
            (cloud, 'php', self.php),
            (cloud, 'occ', self.command),
            (cloud, 'view', self.view),
            (dav, 'home', lambda job: ('home-' + job.owner.replace('-', ''), job.task['volume'])),
            (disks, 'namespace', lambda owner: dict(metadata=dict(name='coder-u-' + owner))),
            (disks, 'STATE', self.root),
            (disks.Experiment, 'phase', lambda disk: 'ready'),
            (disks.Experiment, 'volume', lambda disk: self.volumes[disk.owner]),
            (
                mounts,
                'health',
                lambda handle: dict(
                    volume=dict(replicas=[{'node': 'lab-t4-01'}]), shareManager=dict(node='lab-t4-02')
                ),
            ),
        ):
            stack.enter_context(patch.object(module, attr, method))
        self.a = self.case('one', 340001)
        self.b = self.case('two', 340002)

    def case(self, username, posix):
        job, row = student(username, posix)
        job.settings = dict(exchange=True, projects=True)
        job.task['volume'] = 'pvc-' + str(uuid4())
        job.report = Mock()
        row.update(phase='ready', pvc_uid=str(uuid4()))
        disk = disks.attach(job, row)
        self.volumes[disk.owner] = (row['pvc_uid'], 'pvc-' + row['pvc_uid'])
        return job, disk, row

    def get(self, kind, name=None, ns=None, *, optional=False, selector=None):
        if kind == 'pods':
            self.assertTrue(selector.startswith('app=lab-exchange-dav,'))
            result = []
            for (k, n, space), item in self.items.items():
                if space == ns and k == 'deployment':
                    pod = deepcopy(item['spec']['template'])
                    pod['metadata'].update(uid=item['metadata']['uid'], namespace=ns)
                    pod['status'] = dict(podIP='127.0.0.1', conditions=[dict(type='Ready', status='True')])
                    result.append(pod)
            return dict(items=result)
        return deepcopy(self.items.get((kind.lower(), name, ns)))

    def kube(self, *args, data=None, **options):
        if 'rollout' in args:
            return b''
        if args[0] == 'exec':
            if len(json.loads(data)) == 2:
                return b'1' if self.busy else b'0'
            return b'[[0,207],[0,401],[0,401],[0,404]]'
        body = json.loads(data)
        if 'create' in args:
            kind, meta = body['kind'], body['metadata']
            self.assertIn(kind, objects.RESOURCE)
            if kind == 'Deployment':
                self.assertIn('system:serviceaccount:lab-publisher:exchange-dav', args)
            if '--dry-run=server' in args:
                return b''
            key = kind.lower(), meta['name'], meta['namespace']
            self.assertNotIn(key, self.items)
            if kind == 'Service':
                body['spec']['clusterIP'] = '127.0.0.2'
            meta.update(uid=str(uuid4()), resourceVersion='2')
            self.items[key] = body
            self.created.append(key)
            return b''
        if 'patch' in args:
            self.assertIn('system:serviceaccount:lab-publisher:exchange-dav', args)
            ns = args[args.index('-n') + 1]
            key = ('deployment', args[args.index('patch') + 2], ns)
            self.assertEqual(self.items[key]['metadata']['uid'], body[0]['value'])
            self.assertEqual(self.items[key]['spec'], body[1]['value'])
            self.assertEqual(body[2]['path'], '/spec/template/spec')
            target = deepcopy(self.items[key])
            target['spec']['template']['spec'] = body[2]['value']
            if '--dry-run=none' in args:
                self.items[key] = target
            return json.dumps(target).encode()
        self.assertIn('delete', args)
        raw = args[args.index('delete') + 1]
        ns, resource, name = raw.rsplit('/', 3)[-3:]
        (kind,) = [k.lower() for k, (_, res) in objects.RESOURCE.items() if res == resource]
        key = (kind, name, ns)
        self.assertEqual(body['preconditions']['uid'], self.items[key]['metadata']['uid'])
        self.revoked.append(key)
        del self.items[key]
        return b''

    def php(self, code, params):
        self.certs.add(params[0])
        return SimpleNamespace(returncode=0)

    def command(self, args):
        if args[0] == 'security:certificates':
            return SimpleNamespace(stdout=' '.join(self.certs))
        if args[0] == 'security:certificates:remove':
            self.certs.remove(args[1])
            return
        return self.occ(args)

    def view(self, params):
        action, user, mount, sid = params
        (found,) = [m for m in self.occ.mounts if str(m['mount_id']) == str(mount)]
        self.assertEqual(found['applicable_users'], [user])
        key = user, sid
        if action == 'off':
            self.active.pop(key, None)
            return 'off'
        if action == 'enable':
            self.active[key] = mount
            return 'enabled'
        self.assertIn(key, self.active)
        if self.fail == key:
            self.fail = None
            raise control.Guard('mount', retry=True)
        return 'active'

    def test_failure_second_owner_and_retry_then_close_in_reverse(self):
        _, one, _ = self.a
        _, two, _ = self.b
        self.fail = (one.cloud_user, one.sid)
        with self.assertRaises(control.Guard) as caught:
            mounts.publish(*self.a)
        self.assertTrue(caught.exception.retry)
        mounts.publish(*self.b)
        mounts.publish(*self.a)
        self.assertEqual(len(self.occ.mounts), 2)
        self.assertEqual(len(self.active), 2)
        self.assertEqual(sum(k == 'deployment' for k, _, _ in self.created), 2)
        self.assertEqual(len(self.occ.scopes), 2)
        self.occ.delete_receipt_lost = True
        mounts.close(*self.b)
        self.assertFalse(self.occ.delete_receipt_lost)
        mounts.close(*self.b)
        self.assertEqual(set(self.active), {(one.cloud_user, one.sid)})
        self.assertTrue(self.get('deployment', one.name, one.ns))
        self.assertFalse(self.get('deployment', two.name, two.ns))
        self.assertEqual(len(self.occ.scopes), 1)
        mounts.close(*self.a)
        self.assertFalse(self.active or self.items or self.certs or self.occ.scopes or self.occ.mounts)
        for _, disk, _ in (self.a, self.b):
            self.assertTrue((disk.directory / 'volume.json').exists())

    def test_downgrade_waits_for_idle_and_removes_only_home(self):
        job, disk, _ = self.a
        mounts.publish(*self.a)

        def claims():
            volumes = self.get('deployment', disk.name, disk.ns)['spec']['template']['spec']['volumes']
            return [
                v['persistentVolumeClaim']['claimName'] for v in volumes if 'persistentVolumeClaim' in v
            ]

        self.assertEqual(len(claims()), 2)
        self.busy = True
        job.settings['projects'] = False
        with self.assertRaises(control.Guard):
            mounts.publish(*self.a)
        self.assertEqual(len(claims()), 2)
        self.busy = False
        mounts.publish(*self.a)
        self.assertEqual(claims(), [disk.claim])
        self.assertEqual(len(self.occ.mounts), 1)
        self.assertFalse(self.active)
        job.settings['projects'] = True
        mounts.publish(*self.a)
        self.assertEqual(len(claims()), 2)
        self.assertEqual(len(self.active), 1)

    def test_retry_after_mount_deleted_keeps_active_transfer_alive(self):
        mounts.publish(*self.a)
        _, disk, record = self.a
        cloud.close(dav.Backend(disk, record['pvc_uid']))
        self.busy = True
        with self.assertRaises(control.Guard) as raised:
            mounts.close(*self.a)
        self.assertTrue(raised.exception.retry)
        self.assertTrue(self.get('deployment', disk.name, disk.ns))
        self.busy = False
        mounts.close(*self.a)
        self.assertFalse(self.items or self.active or self.occ.scopes)

    def test_missing_receipt_is_safe_only_for_an_unpublished_volume(self):
        _, disk, _ = self.a
        mounts.close(*self.a)
        self.items['secret', 'exchange-dav-auth-' + disk.sid, disk.ns] = {'kind': 'Secret'}
        with self.assertRaises(control.Guard):
            mounts.close(*self.a)
        self.items.clear()
        self.occ.scopes.append(dict(user=disk.cloud_user))
        with self.assertRaises(control.Guard):
            mounts.close(*self.a)
        self.assertFalse(self.revoked or self.occ.writes)

    def test_recreated_mount_is_not_removed(self):
        mounts.publish(*self.a)
        self.occ.mounts[0]['mount_id'] += 1
        with self.assertRaises(cloud.external.OccError):
            mounts.close(*self.a)
        self.assertTrue(self.occ.scopes and self.occ.mounts and self.active)
        self.assertNotIn('files_external:delete', self.occ.writes)

    def test_foreign_claim_aborts_before_revocation(self):
        mounts.publish(*self.a)
        _, disk, _ = self.a
        live = self.items['deployment', disk.name, disk.ns]
        live['spec']['template']['spec']['volumes'][0]['persistentVolumeClaim']['claimName'] = self.b[
            1
        ].claim
        with self.assertRaises(control.Guard):
            mounts.close(*self.a)
        self.assertEqual(len(self.active), 1)
        self.assertFalse(any(k == 'deployment' for k, _, _ in self.revoked))

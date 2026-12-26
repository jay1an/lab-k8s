"""One interpreter, two students, interrupted provisioning and a retained disk."""

from contextlib import ExitStack
from copy import deepcopy
from unittest.mock import Mock
from pathlib import Path
import json
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations/r79'))
import student_bootstrap as boot
import student_control as control
import student_objects as objects
import student_disks as disks
from student_cloud import mapped


def student(name, posix):
    owner, subject, sid = str(uuid4()), str(uuid4()), uuid4().hex
    job = SimpleNamespace(user=name, owner=owner, sub=subject, ns='coder-u-' + owner, task=dict(uid=posix))
    record = dict(
        coder_uuid=owner,
        storage_id=sid,
        nc_uid=mapped(subject),
        posix_uid=posix,
        generation=1,
        enabled=True,
        phase='pending',
    )
    return job, record


class OwnerTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.stack = stack
        stack.enter_context(
            patch.object(control, 'kube', side_effect=AssertionError('unexpected cluster call'))
        )
        self.state = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(disks, 'STATE', self.state))
        self.students = [student('sample-one', 250001), student('sample-two', 250002)]
        self.by_owner = {j.owner: row for j, row in self.students}
        stack.enter_context(patch.object(disks, 'namespace', self.namespace))
        stack.enter_context(
            patch.dict(
                sys.modules,
                {
                    'exchange_gate': None,
                    'exchange_pilot': None,
                    'exchange_volume': None,
                    'exchange_ready': None,
                    'exchange_init': None,
                    'exchange_cloud_live': None,
                    'exchange_dav_live': None,
                },
            )
        )

    def namespace(self, owner):
        row = self.by_owner[owner]
        data = {
            'generation': str(row['generation']),
            'uid': str(row['posix_uid']),
            'storage-id': row['storage_id'],
            'claim': 'exchange-' + row['storage_id'],
            'phase': row['phase'],
        }
        return dict(
            metadata=dict(
                name='coder-u-' + owner,
                labels={'lab.example/owner-id': owner, 'lab.example/managed-by': 'lab-runtime'},
                annotations={'lab.example/exchange-' + key: value for key, value in data.items()},
            )
        )

    def test_interleaved_attempts_keep_separate_identities(self):
        a, b = [disks.attach(job, row) for job, row in self.students]
        self.assertNotEqual(a.directory, b.directory)
        self.assertNotEqual(a.claim, b.claim)
        for disk, (job, row) in zip((a, b), self.students, strict=True):
            self.assertEqual(disk, disks.attach(job, row))
            self.assertEqual(disk.owner, job.owner)
            self.assertEqual(disk.ns, job.ns)
            self.assertEqual(disk.binding['nc_uid'], mapped(job.sub))
            self.assertEqual(disk.binding, json.loads((disk.directory / 'binding.json').read_bytes()))
        self.students[0][1]['phase'] = 'revoked'
        self.assertEqual(a.phase(), 'revoked')
        self.assertEqual(b.phase(), 'pending')
        self.students[0][1]['generation'] = 2
        with self.assertRaises(control.Guard):
            a.phase()
        self.assertEqual(b, disks.attach(*self.students[1]))

    def test_reject_mixed_owner_before_creating_a_receipt(self):
        (job, row), (_, other) = self.students
        for field in ('coder_uuid', 'posix_uid', 'nc_uid'):
            with self.assertRaises(control.Guard):
                disks.attach(job, {**row, field: other[field]})
        self.assertFalse(list(self.state.iterdir()))

    def cluster(self):
        for module in (disks, objects, boot):
            self.stack.enter_context(patch.object(module, 'get', self.get))
        for module in (objects, boot):
            self.stack.enter_context(patch.object(module, 'kube', self.kube))
        self.stack.enter_context(patch.object(objects.time, 'sleep'))
        self.items = {}
        self.actions = []
        self.hook = None
        self.index = {j.ns: data for j, data in self.students}

    def get(self, kind, name=None, ns=None, *, optional=False, **kwargs):
        if kind == 'sc':
            return boot.contract.storage_class()
        if ns == boot.LONGHORN:
            if kind == 'volumes.longhorn.io':
                return dict(
                    metadata=dict(name=name),
                    spec=dict(numberOfReplicas=2),
                    status=dict(robustness='healthy'),
                )
            if kind == 'pod':
                return dict(
                    metadata=dict(name=name),
                    spec=dict(nodeName='lab-t4-02'),
                    status=dict(conditions=[dict(type='Ready', status='True')]),
                )
            if kind == 'replicas.longhorn.io':
                return dict(
                    items=[
                        dict(spec=dict(volumeName=volume, nodeID=node), status=dict(currentState='running'))
                        for (kind, volume, _ns) in self.items
                        if kind == 'pv'
                        for node in ('lab-t4-01', 'lab-t4-02')
                    ]
                )
        item = self.items.get((kind.lower(), name, ns))
        if not optional:
            self.assertIsNotNone(item, kind)
        return deepcopy(item)

    def kube(self, *args, data=None, **unused):
        if args[0] == 'wait':
            return b''
        if args[0] == 'logs':
            ns = args[3]
            row = self.index[ns]
            disk = self.get('pvc', 'exchange-' + row['storage_id'], ns)
            volume = disk['metadata']['uid']
            return json.dumps(
                dict(
                    verified=True,
                    source='isolated-init-observation',
                    storage_id=row['storage_id'],
                    coder_uuid=row['coder_uuid'],
                    generation=row['generation'],
                    pvc_uid=volume,
                    volume_handle='pvc-' + volume,
                    files=dict(
                        path='files', exists=True, uid=row['posix_uid'], gid=row['posix_uid'], mode='0700'
                    ),
                    lost_found=dict(path='lost+found', is_dir=True, is_symlink=False),
                    no_symlinks=True,
                )
            ).encode()
        if 'delete' in args:
            path = args[args.index('delete') + 1]
            ns, kind, name = path.rsplit('/', 3)[-3:]
            self.assertIn(kind, ('pods', 'rolebindings', 'roles'))
            item = self.items[(kind[:-1], name, ns)]
            self.assertEqual(json.loads(data)['preconditions']['uid'], item['metadata']['uid'])
            del self.items[(kind[:-1], name, ns)]
            return b''
        self.assertIn('create', args)
        obj = json.loads(data)
        if '--dry-run=server' in args:
            return data
        meta = obj['metadata']
        name, ns = meta['name'], meta['namespace']
        row = self.index[ns]
        meta.update(uid=str(uuid4()), resourceVersion='1')
        key = obj['kind'].lower()
        if key in ('pod', 'persistentvolumeclaim'):
            self.assertIn('system:serviceaccount:lab-publisher:exchange', args)
            self.assertIn(('rolebinding', 'lab-exchange-publisher', ns), self.items)
            self.assertTrue(name.endswith(row['storage_id']))
            self.actions.append((ns, key))
        if key == 'persistentvolumeclaim':
            key = 'pvc'
            volume = 'pvc-' + meta['uid']
            obj['spec']['volumeName'] = volume
            obj.update(status=dict(phase='Bound', capacity=dict(storage='10Gi')))
            link = dict(name=name, uid=meta['uid'], namespace=ns)
            spec = dict(
                storageClassName=boot.contract.CLASS,
                claimRef=link,
                accessModes=['ReadWriteMany'],
                capacity=dict(storage='10Gi'),
                persistentVolumeReclaimPolicy='Retain',
                csi=dict(driver='driver.longhorn.io', volumeHandle=volume),
            )
            self.items[('pv', volume, None)] = dict(metadata={}, spec=spec)
        if key == 'pod':
            obj['status'] = dict(phase='Succeeded')
        self.assertNotIn((key, name, ns), self.items)
        self.items[(key, name, ns)] = obj
        if self.hook == key:
            self.hook = None
            raise TimeoutError('no response after successful create')
        return json.dumps(obj).encode()

    def test_alternate_accounts_after_lost_create_and_retry(self):
        self.cluster()
        (job, first), _ = self.students
        job.report = Mock()
        a, b = [disks.attach(j, r) for j, r in self.students]
        self.hook = 'pod'
        with self.assertRaises(TimeoutError):
            boot.prepare(job, a)
        self.students[1][0].report = Mock()
        second = boot.prepare(self.students[1][0], b)
        original = boot.prepare(job, a)
        self.assertNotEqual(original, second)
        self.assertEqual(original, boot.prepare(job, a))
        self.assertEqual(len(self.actions), 4)
        self.assertEqual(set(row[0] for row in self.items), {'pv', 'pvc'})
        self.assertTrue((a.directory / 'verified.json').is_file())
        self.assertTrue((b.directory / 'verified.json').is_file())
        # Reopening after a revoke reuses the retained PVC without a bootstrap Pod.
        first.update(generation=2, retained_uid=original)
        newer = disks.attach(job, first)
        job.exchange = Mock()
        job.exchange.side_effect = (
            lambda *args, **kw: first.update(phase='ready', pvc_uid=original) or first
        )
        self.assertEqual(disks.provision(job, first, newer)['pvc_uid'], original)
        self.assertEqual(len(self.actions), 4)
        self.assertNotEqual(a.directory, newer.directory)
        self.assertEqual(a.volume(), newer.volume())

    def test_closing_does_not_create_or_repair_a_disk(self):
        self.cluster()
        job, row = self.students[0]
        job.report = Mock()
        disk = disks.attach(job, row)
        self.assertIsNone(boot.prepare(job, disk, closing=True))
        self.assertEqual(self.actions, [])
        self.hook = 'pvc'
        with self.assertRaises(TimeoutError):
            boot.prepare(job, disk)
        row['generation'] += 1
        with self.assertRaises(control.Guard):
            boot.prepare(job, disks.attach(job, row))
        self.assertEqual(len(self.actions), 1)

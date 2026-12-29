"""Fixture-only mounted disk sampling, rollover, identity and publication tests."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from r75 import mounted as m, disk_projection as projection, disk_release

OWNER = '11111111-1111-4111-8111-111111111111'
PVC = '22222222-2222-4222-8222-222222222222'
NS = 'coder-u-' + OWNER
POD = '33333333-3333-4333-8333-333333333333'
NOW = 1800000000
# Same synthetic volume digest as TestMountedDiskBindingAndAge.
EXPECTED_BINDING = '06deb1bbca940434e4fc8e58b4b98f1c17afb4e56cf93f822974924bd635d477'


def date(age):
    return datetime.fromtimestamp(NOW-age, timezone.utc).isoformat()


def fixture(kind='home', owner=OWNER, cloud=True, node='lab-t4-01'):
    ns = 'coder-u-' + owner
    storage = 'a' * 32
    home = kind == 'home'
    uid = PVC if home else str(UUID(int=420))
    volume = 'static-home' if home else 'pvc-' + uid
    handle = 'static-handle' if home else volume
    name = 'home-' + UUID(owner).hex if home else 'exchange-' + storage
    alias = ('personal' if cloud else 'home') if home else 'exchange'
    pod_uid = POD if cloud else str(UUID(int=421))
    labels = {'app': 'lab-exchange-dav' if cloud else 'coder-workspace', 'lab.example/storage-id': storage}
    if not cloud:
        labels.update({'lab.example/owner-id': owner, 'lab.example/workspace-id': 'w', 'lab.example/managed-by': 'lab-runtime'})
    pod = dict(metadata=dict(uid=pod_uid, namespace=ns, labels=labels, creationTimestamp=date(500)),
               status=dict(phase='Running', conditions=[dict(type='Ready', status='True')]),
               spec=dict(nodeName=node, volumes=[dict(name=alias, persistentVolumeClaim=dict(claimName=name))]))
    storage_class = f'lab-{kind}-longhorn'
    claim = dict(metadata=dict(namespace=ns, uid=uid, name=name, labels={'lab.example/owner-id': owner},
                               creationTimestamp=date(800)), status=dict(phase='Bound'),
                 spec=dict(storageClassName=storage_class, volumeName=volume, accessModes=['ReadWriteMany']))
    source = dict(storageClassName=storage_class, claimRef=dict(name=name, namespace=ns, uid=uid),
                  csi=dict(driver='driver.longhorn.io', volumeHandle=handle))
    pv = dict(metadata=dict(name=volume), status=dict(phase='Bound'), spec=source)
    reading = dict(name=alias, time=date(120), pvcRef=dict(name=name, namespace=ns), capacityBytes=100,
                   availableBytes=30, usedBytes=65, inodes=20, inodesFree=15)
    stats = dict(podRef=dict(uid=pod_uid, namespace=ns), volume=[reading])
    return pod, claim, pv, stats


def sample(data, again=None, other=None):
    pod, claim, pv, stats = data
    pods = [pod] if other is None else [pod, other[0]]
    def query(kind, *_):
        return {'items': [pv if kind == 'pv' else claim]}
    def read(node):
        return [other[3]] if node == 'lab-t4-02' and other else [None, {}, stats]
    return m.collect(pods, lambda: pods if again is None else again, query, read, NOW)


class Mounted(unittest.TestCase):
    def test_release_requires_fresh_complete_projection_and_only_stages_empty_objects(self):
        _, count, readings = sample(fixture())
        initial = projection.template()
        server = deepcopy(initial)
        server['metadata'].update(resourceVersion='20', uid=POD)
        k = Mock(side_effect=['', json.dumps(initial)])
        disk_release.ensure(k, 'check')
        self.assertEqual(k.call_count, 2)
        self.assertIn('--dry-run=server', k.call_args.args)
        self.assertEqual(k.call_args.kwargs['obj'], initial)
        k = Mock(side_effect=['', json.dumps(initial), '', json.dumps(server)])
        disk_release.ensure(k, 'stage')
        self.assertEqual(k.call_count, 4)
        self.assertNotIn('--dry-run=server', k.call_args_list[2].args)
        with patch.object(disk_release.time, 'time', return_value=NOW):
            for action in ('release', 'verify'):
                for data in (initial['data'][projection.FILE],
                             projection.encode(NOW, count, 0, {}),
                             projection.encode(NOW, count, count, {})):
                    server['data'][projection.FILE] = data
                    with self.assertRaises(ValueError):
                        disk_release.ensure(Mock(return_value=json.dumps(server)), action)
                server['data'][projection.FILE] = projection.encode(NOW, count, count, readings)
                k = Mock(return_value=json.dumps(server))
                disk_release.ensure(k, action)
                k.assert_called_once()
                self.assertEqual(k.call_args.args[0], 'get')
        self.assertEqual(disk_release.summary(server, NOW), (1, 1, 0))
        readings[EXPECTED_BINDING]['free_files'] = 0
        server['data'][projection.FILE] = projection.encode(NOW, count, count, readings)
        self.assertEqual(disk_release.summary(server, NOW), (1, 1, 1))

    def test_stopped_workspace_and_distinct_drives(self):
        live, expected, fresh = sample(fixture())
        self.assertEqual((live, expected, set(fresh)), ({EXPECTED_BINDING}, 1, {EXPECTED_BINDING}))
        self.assertEqual(fresh[EXPECTED_BINDING]['at'], NOW - 120)
        self.assertEqual(fresh[EXPECTED_BINDING]['available'], 30)  # don't count reserved space
        exchange, total, values = sample(fixture('exchange'))
        self.assertEqual(total, 1)
        self.assertEqual(exchange, set(values))
        self.assertNotIn(EXPECTED_BINDING, values)
        self.assertEqual(sample(fixture(cloud=False))[2], fresh)

    def test_stale_duplicate_unmounted_and_replaced_volumes(self):
        ws = fixture(cloud=False, node='lab-t4-02')
        ws[3]['volume'][0].update(time=date(30), availableBytes=1)
        live, count, rows = sample(fixture(), other=ws)
        self.assertEqual((count, len(rows), rows[EXPECTED_BINDING]['available']), (1, 1, 1))
        self.assertEqual(m.merge(rows, NOW, live, sample(fixture())[2]), rows)
        self.assertEqual(m.merge(rows, NOW, live, {}), rows)
        self.assertEqual(m.merge(rows, NOW, {'replacement'}, {}), {})
        self.assertEqual(m.merge(rows, NOW + m.RETENTION, live, {}), {})
        self.assertEqual(sample(fixture(), [ws[0]])[2], {})
        self.assertEqual(sample(fixture(), [])[2], {})

    def test_refuse_mixups_and_inconsistent_data(self):
        for change in ({'time': date(181)}, {'time': date(-1)}, {'inodesFree': 21}, {'capacityBytes': 0},
                       {'availableBytes': 36}, {'availableBytes': None}, {'usedBytes': True}, {'inodes': -1},
                       {'pvcRef': {'namespace': NS, 'name': 'other'}}, {'name': 'home'}):
            data = fixture()
            data[3]['volume'][0].update(change)
            self.assertFalse(sample(data)[2], change)
        for index, path, value in (
                (0, 'metadata.uid', PVC), (0, 'metadata.deletionTimestamp', date(1)),
                (0, 'metadata.creationTimestamp', date(60)), (0, 'spec.nodeName', 'other'),
                (1, 'metadata.uid', POD), (1, 'metadata.namespace', 'other'),
                (1, 'spec.storageClassName', 'other'), (1, 'status.phase', 'Pending'),
                (2, 'spec.claimRef.uid', POD), (2, 'spec.csi.driver', 'other'),
                (3, 'podRef.namespace', 'other'), (3, 'podRef.uid', PVC)):
            data = fixture()
            part = data[index]
            keys = path.split('.')
            for key in keys[:-1]:
                part = part[key]
            part[keys[-1]] = value
            self.assertEqual(sample(data)[2], {}, path)

    def test_atomic_projection_refuses_foreign_or_concurrent_changes(self):
        live, count, rows = sample(fixture())
        config = projection.template()
        config['metadata'].update(resourceVersion='17', uid=POD)
        def publish(value):
            projection.save(Mock(return_value=value), 'example', NOW, live, count, rows, m.merge)
        def answer(*args, input, **kwargs):
            self.assertNotIn(b'--force', str(args).encode())
            self.assertNotIn(PVC.encode(), input)
            self.assertNotIn(OWNER.encode(), input)
            self.assertNotIn(b'static-home', input)
            obj = json.loads(input)
            self.assertEqual(obj['metadata']['resourceVersion'], '17')
            self.assertEqual(projection.decode(obj)['volumes'], rows)
            return subprocess.CompletedProcess(args, 0, input)
        with patch.object(projection.subprocess, 'run', side_effect=answer) as run:
            publish(config)
            later = deepcopy(config)
            later['data'][projection.FILE] = projection.encode(NOW + 1, 1, 1, rows)
            publish(later)
            for update in ({'labels': {}}, {'name': 'other'}, {'finalizers': ['hold']}, {'namespace': 'other'}):
                copy = deepcopy(config)
                copy['metadata'].update(update)
                with self.assertRaises(ValueError):
                    publish(copy)
            run.assert_called_once()
            run.side_effect = subprocess.CalledProcessError(1, ['kubectl'])
            with self.assertRaises(subprocess.CalledProcessError):
                publish(config)
            self.assertEqual(run.call_count, 2)

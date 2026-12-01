#!/usr/bin/env python3
"""Small synthetic checks using the actual Longhorn CR object shape."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import unittest


class Client:
    def get(self, kind, name, namespace=None):
        if kind == 'PersistentVolumeClaim':
            return {'metadata': {'name': name, 'namespace': namespace, 'uid': 'claim-uid'},
                    'spec': {'volumeName': 'registered-pv'}}
        if kind == 'PersistentVolume':
            return {'metadata': {'name': name}, 'spec': {
                'claimRef': {'name': 'registered-claim', 'namespace': 'coder-u-'+OWNER, 'uid': 'claim-uid'},
                'csi': {'driver': 'driver.longhorn.io', 'volumeHandle': 'lh-volume'}}}
        if kind == 'Volume':
            return {'metadata': {'name': name}, 'status': {'currentNodeID': 'attach-node', 'state': 'attached'}}
        if kind == 'Node':
            return {'spec': {'disks': {'disk-entry': {'path': '/data/longhorn'}}},
                    'status': {'diskStatus': {'disk-entry': {'diskUUID': 'disk-uuid', 'diskPath': '/data/longhorn'}}}}
        return None

    def list(self, kind, namespace=None, *args, **kwargs):
        if kind in ('Replica', 'replicas.longhorn.io', 'replicas'):
            return {'items': [{'metadata': {'name': 'lh-replica'}, 'spec': {
                'volumeName': 'lh-volume', 'nodeID': 'replica-node', 'diskID': 'disk-uuid',
                'diskPath': '/data/longhorn', 'failedAt': ''}}]}
        return {'items': []}


OWNER = '11111111-1111-4111-8111-111111111111'


class Cases(unittest.TestCase):
    def setUp(self):
        self.run = tempfile.TemporaryDirectory()
        self.addCleanup(self.run.cleanup)
        self.registry = Path(self.run.name)/'registry.json'
        self.registry.write_text(json.dumps({'version': 1, 'users': {OWNER: {
            'project_id': 100000, 'binding': {'namespace': 'coder-u-'+OWNER,
              'claim': 'registered-claim', 'volume': 'registered-pv'}}}}))

    def test_real_zero_nfs_positive(self):
        class Quota:
            def quota(self, project): return {'bytesUsed': 0, 'blocks': 1024}
            def state(self): return {'accounting': True, 'enforcement': True}
        sample = observe.NFSQuotaObserver(self.registry, Quota(), self.run.name).sample(OWNER)
        self.assertEqual(sample['measurement']['status'], 'fresh')
        self.assertEqual(sample['measurement']['used_bytes'], 0)

    def test_longhorn_real_cr_shape(self):
        sample = observe.LonghornLocator(Client(), self.registry).locate(OWNER)
        self.assertEqual(sample['status'], 'fresh', sample)
        self.assertEqual(sample['nodes'], [{'name': 'replica-node', 'disk_path': '/data/longhorn'}])

    def test_missing_quota_usage_is_not_fresh(self):
        class Quota:
            def quota(self, project): return {'blocks': 1024}
            def state(self): return {'accounting': True, 'enforcement': True}
        sample = observe.NFSQuotaObserver(self.registry, Quota(), self.run.name).sample(OWNER)
        self.assertNotEqual(sample['measurement']['status'], 'fresh')

    def test_producer_has_w2_receiver_fields(self):
        sample = observe.producer_document(OWNER, 'registered-pv', measurement={
            'kind': 'project_quota', 'source': 'quota-helper', 'status': 'fresh',
            'project_id': 100000, 'used_bytes': 0, 'sampled_at': '2026-11-29T10:00:00Z'}, location={
            'kind': 'nfs', 'status': 'fresh', 'nodes': [{'name':'storage-node','disk_path':'/data'}],
            'observed_at': '2026-11-29T10:00:00Z'})
        missing = {'owner_id', 'volume_name', 'backend_kind', 'observed_at'} - sample.keys()
        self.assertFalse(missing, 'producer document cannot be sent to W2: '+str(sorted(missing)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.source/'services/lab-storage'))
    from lab_storage import observe
    unittest.main(argv=[sys.argv[0]], verbosity=2)

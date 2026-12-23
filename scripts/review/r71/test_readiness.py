"""No cluster or credentials are needed for these checks."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations/r71'))
import readiness as check


class Prerequisites(unittest.TestCase):
    def test_missing_or_wrong_sc(self):
        self.assertFalse(check.home_class({}).ok)
        good = dict(provisioner='driver.longhorn.io', allowVolumeExpansion=True, volumeBindingMode='Immediate')
        self.assertTrue(check.home_class(good).ok)
        self.assertFalse(check.home_class({**good, 'allowVolumeExpansion': False}).ok)

    def test_cache_requires_exact_digest_on_each_worker(self):
        image = 'example/cpu@sha256:' + 'a' * 64
        nodes = [dict(metadata=dict(name=name, labels={'lab.example/role': 'compute'}), spec={},
                      status={'images': [{'names': [image]}]}) for name in check.COMPUTE]
        self.assertTrue(check.initializer(nodes, image).ok)
        self.assertFalse(check.initializer(nodes, image[:-1] + 'b').ok)
        nodes[0]['status']['images'] = []
        self.assertFalse(check.initializer(nodes, image).ok)
        nodes[0]['status'] = nodes[1]['status']
        nodes[0]['spec']['unschedulable'] = True
        self.assertFalse(check.initializer(nodes, image).ok)

    def test_live_endpoint_must_match_package_service_and_port(self):
        slice_ = dict(metadata={'labels': {'kubernetes.io/service-name': check.INDEX}},
                      ports=[dict(port=8443)], endpoints=[dict(conditions={'ready': True})])
        self.assertTrue(check.index_ready([slice_]).ok)
        self.assertFalse(check.index_ready([dict(slice_, ports=[dict(port=443)])]).ok)
        self.assertFalse(check.index_ready([dict(slice_, metadata={'labels': {}})]).ok)
        slice_['endpoints'][0]['conditions']['terminating'] = True
        self.assertFalse(check.index_ready([slice_]).ok)

    def test_no_adding_free_bytes_across_volumes(self):
        disk = dict(conditions=[dict(type=condition, status='True') for condition in ('Ready', 'Schedulable')],
                    storageMaximum=120 << 30, storageReserved=10 << 30, storageAvailable=110 << 30,
                    storageScheduled=80 << 30)
        nodes = [dict(metadata=dict(name=name),
                      spec=dict(allowScheduling=True, disks={'ssd': {'allowScheduling': True}}),
                      status=dict(diskStatus={'ssd': disk.copy()})) for name in check.COMPUTE]
        self.assertFalse(check.home_disks(nodes).ok)
        nodes[0]['status']['diskStatus']['ssd']['storageScheduled'] = 60 << 30
        self.assertTrue(check.home_disks(nodes).ok)
        nodes[0]['spec']['disks']['ssd']['allowScheduling'] = False
        self.assertFalse(check.home_disks(nodes).ok)


if __name__ == '__main__':
    unittest.main()

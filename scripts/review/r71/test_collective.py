"""The diagnostic must use disposable resources and verify every rank."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from r278 import probe


class CollectiveTest(unittest.TestCase):
    def test_only_local_ephemeral_storage(self):
        profile = probe.profiles()[0]
        for rank in (0, 1):
            pod = probe.pod('check', rank, 'compute', profile, 2, '172.21.2.4')
            spec = pod['spec']
            self.assertFalse(spec['automountServiceAccountToken'])
            self.assertTrue(all(set(v) == {'name','emptyDir'} for v in spec['volumes']))
            self.assertEqual(spec['containers'][0]['resources']['requests'][probe.GPU], '2')
            self.assertEqual(spec['containers'][0]['image'].split('@')[-1], profile['image_digest'])
        spec = probe.isolation('check')['spec']
        self.assertEqual(spec['egress'][0]['to'], spec['ingress'][0]['from'])
        self.assertEqual(spec['ingress'][0]['from'],
                         [{'podSelector': {'matchLabels': {'lab.example/probe': 'check'}}}])

    def test_nccl_library_banner_disjoint_from_numeric_samples(self):
        logs = ['TCP '+json.dumps(dict(source=i,median_gbit_s=7))+'\n' for i in range(2)]
        logs[0] += 'NCCL version 2.25.1+cuda12.8\nVERIFIED 1\nVERIFIED 0\n'
        for size in [1,16,64]:
            logs[0] += 'NCCL '+json.dumps(dict(mib=size,p50_ms=1,ranks=4))+'\n'
        logs[1] += 'VERIFIED 3\nVERIFIED 2\n'
        probe.verify(logs,2)
        for bad in ['VERIFIED 3', 'VERIFIED 2\nVERIFIED 2','VERIFIED 1\nVERIFIED 2']:
            with self.assertRaises(RuntimeError):
                probe.verify([logs[0],logs[1].split('VERIFIED')[0]+bad],2)

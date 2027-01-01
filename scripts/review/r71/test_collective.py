"""The diagnostic must use disposable resources and verify every rank."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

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
        logs = ['DRIVER 580.178.04\nTCP '+json.dumps(dict(source=i,median_gbit_s=7))+'\n' for i in range(2)]
        logs[0] += 'NCCL version 2.25.1+cuda12.8\nVERIFIED 1\nVERIFIED 0\n'
        for size in [1,16,64]:
            logs[0] += 'NCCL '+json.dumps(dict(mib=size,p50_ms=1,ranks=4))+'\n'
        logs[1] += 'VERIFIED 3\nVERIFIED 2\n'
        self.assertEqual(probe.verify(logs, 2), '580.178.04')
        with self.assertRaises(RuntimeError):
            probe.verify([logs[0], logs[1].replace('580.178.04', '600.1')], 2)
        for bad in ['VERIFIED 3', 'VERIFIED 2\nVERIFIED 2','VERIFIED 1\nVERIFIED 2']:
            with self.assertRaises(RuntimeError):
                probe.verify([logs[0],logs[1].split('VERIFIED')[0]+bad],2)

    def test_exact_pair_never_substitutes_busy_hosts_or_environments(self):
        from types import SimpleNamespace
        p = dict(gpu_type_id='other-gpu', node_model='Next', gpu_tier='premium',
                 environment='model-lab', max_cards=4)
        fleet = {name: SimpleNamespace(gpu_type_id=p['gpu_type_id'], cards=4)
                 for name in ('compute-a', 'compute-b', 'compute-c')}
        nodes = [dict(metadata=dict(name=n, labels=probe.selector(n, p)), spec={},
                      status=dict(allocatable={probe.GPU: '4'},
                                  conditions=[dict(type='Ready', status='True')])) for n in fleet]
        hosts = ('compute-c', 'compute-b')
        with patch.object(probe, 'profiles', return_value=[p]), patch.object(probe, 'NODES', fleet):
            def choose(busy=(), env='model-lab', names=hosts):
                return probe.select_pair(nodes, busy, 'other-gpu', 4, env, names)

            self.assertEqual(choose(), (p, sorted(hosts)))
            with self.assertRaises(RuntimeError):
                choose(busy=['compute-c'])
            with self.assertRaises(RuntimeError):
                choose(env='other')
            with self.assertRaises(RuntimeError):
                choose(names=('compute-c', 'compute-c'))

"""Keep driver support, image CUDA and device count independently observable."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from lab_health import gpu
from r72 import hardware
from compute_fleet import Node
import training_catalog

T4 = gpu.NODES['lab-t4-01']


def snapshot(age=10):
    return {
        'observedAt': (datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat(),
        'gpus': [
            {
                'index': i,
                'uuid': f'GPU-12345678-9000-0000-0000-{i:012x}',
                'model': 'Tesla T4',
                'memoryTotalMiB': 15360,
                'details': {'driver': '580.178.04', 'driver_cuda': '13.0', 'compute_capability': '7.5'},
            }
            for i in range(2)
        ],
    }


class Telemetry(unittest.TestCase):
    def test_one_stale_collector_does_not_hide_other_gpu_node(self):
        kube = Mock()
        kube.get.side_effect = [
            hardware.READER,
            '60',
            hardware.SENSOR,
            json.dumps(snapshot(90)),
            hardware.SENSOR,
            json.dumps(snapshot()),
        ]
        reader, first, second = gpu.telemetry(kube)
        self.assertEqual([r.status for r in (reader, first, second)], ['ok', 'fail', 'ok'])
        self.assertIn('采样时间', first.detail)
        self.assertIn('支持至 CUDA 13.0', second.detail)
        self.assertIn('镜像 CUDA 12.8', second.detail)

    def test_unsupported_or_mixed_cards_and_malformed_driver(self):
        for key, value in [
            ('driver_cuda', '12.7'),
            ('driver_cuda', 'broken'),
            ('compute_capability', '7.0'),
            ('driver', '580.0'),
            ('driver', 'not a version'),
        ]:
            row = snapshot()
            row['gpus'][0]['details'][key] = value
            self.assertTrue(gpu.problem(row, 120, T4, set()), key)
        row = snapshot()
        row['gpus'][1]['index'] = 0
        self.assertTrue(gpu.problem(row, 120, T4, set()))
        self.assertGreater(gpu.cuda('12.10'), gpu.cuda('12.8'))
        self.assertTrue(gpu.problem(snapshot(-300), 120, T4, set()))

    def test_unreleased_binaries_and_missing_sample(self):
        kube = Mock()
        kube.get.side_effect = ['old', '', 'old', hardware.SENSOR, 'invalid-private-body']
        results = list(gpu.telemetry(kube))
        self.assertEqual([r.status for r in results], ['fail', 'fail', 'fail'])
        self.assertNotIn('private-body', results[-1].detail)

    def test_repeated_gpu_id_and_failed_reader_do_not_hide_nodes(self):
        kube = Mock()
        first = snapshot()
        kube.get.side_effect = [
            TimeoutError(),
            hardware.SENSOR,
            json.dumps(first),
            hardware.SENSOR,
            json.dumps(first),
        ]
        reader, left, right = gpu.telemetry(kube)
        self.assertEqual([r.status for r in (reader, left, right)], ['fail', 'ok', 'fail'])
        self.assertIn('重复', right.detail)
        self.assertNotIn(first['gpus'][0]['uuid'], right.detail)
        first['gpus'][0]['uuid'] = first['gpus'][1]['uuid']
        self.assertIn('重复', gpu.problem(first, 60, T4, set()))
        first['gpus'][1]['index'] = True
        self.assertIn('编号', gpu.problem(first, 60, T4, set()))

    def test_eight_card_compute_only_machine_checks_every_environment(self):
        node = Node('lab-next', 'next-80', 8, False)
        profile = dict(
            training_catalog.profiles()[0],
            gpu_type_id=node.gpu_type_id,
            gpu_tier='premium',
            product='Next 80',
            node_model='Next-80',
            compute_capability='9.0',
            visible_memory_mib=80000,
            max_cards=8,
            nominal_memory_gib=80,
        )
        later = dict(profile, environment='newer', image_digest='sha256:' + 'e' * 64, cuda='13.1')
        sample = snapshot()
        original = sample['gpus'][0]
        sample['gpus'] = [
            dict(
                original,
                index=i,
                uuid=f'GPU-12345678-9000-0000-0000-{i:012x}',
                model='Next 80',
                memoryTotalMiB=80000,
                details=dict(original['details'], compute_capability='9.0'),
            )
            for i in range(8)
        ]
        labels = {
            'lab.example/pool': 'gpu-premium',
            'lab.example/gpu-model': 'Next-80',
            'lab.example/role': 'compute',
            'kubernetes.io/hostname': node.name,
        }
        images = ['lab.local/gpu-dev@' + p['image_digest'] for p in (profile, later)]
        status = {'allocatable': {'nvidia.com/gpu': '8'}, 'images': [{'names': images}]}
        row = {'metadata': {'labels': labels}, 'status': status}
        with (
            patch.dict(gpu.NODES, {node.name: node}, clear=True),
            patch.object(training_catalog, 'profiles', return_value=[profile, later]),
        ):
            self.assertIn('CUDA', gpu.problem(sample, 60, node, set()))
            for card in sample['gpus']:
                card['details']['driver_cuda'] = '13.1'
            self.assertFalse(gpu.problem(sample, 60, node, set()))
            table = {node.name: row}
            self.assertTrue(all(r.status == 'ok' for r in gpu.inventory(table)))
            images.pop()
            labels['lab.example/pool'] = 'gpu-standard'
            self.assertEqual([r.status for r in gpu.inventory(table)], ['ok', 'fail', 'warn'])
            labels['lab.example/pool'] = 'gpu-premium'
            table['unapproved'] = row
            self.assertIn('unapproved', list(gpu.inventory(table))[1].detail)

    def test_release_uses_pinned_order_and_static_profile_fields_only(self):
        first = training_catalog.profiles()[0]
        later = dict(first, environment='other', image_digest='sha256:' + 'e' * 64)
        versions = {'old': (first,), 'new': (first, later)}
        caps = {
            'launchers': ['python', 'torchrun'],
            'profiles': [dict(first, total=10, available=4), dict(later)],
        }
        with patch.object(training_catalog, 'profiles', side_effect=versions.__getitem__):
            self.assertTrue(training_catalog.compatible('old', 'new'))
            self.assertFalse(training_catalog.compatible('new', 'old'))
            self.assertTrue(training_catalog.matches(caps, 'new'))
            self.assertFalse(training_catalog.matches(caps, 'old'))
            caps['profiles'].reverse()
            self.assertFalse(training_catalog.matches(caps, 'new'))
            caps['profiles'].reverse()
            caps['profiles'][0]['image_digest'] = later['image_digest']
            self.assertFalse(training_catalog.matches(caps, 'new'))

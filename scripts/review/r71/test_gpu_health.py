"""Keep driver support, image CUDA and device count independently observable."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from lab_health import gpu
from r72 import hardware


def snapshot(age=10):
    return {
        'observedAt': (datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat(),
        'gpus': [
            {'index': i, 'model': 'Tesla T4', 'memoryTotalMiB': 15360,
             'details': {'driver': '580.178.04', 'driver_cuda': '13.0', 'compute_capability': '7.5'}}
            for i in range(2)
        ],
    }


class Telemetry(unittest.TestCase):
    def test_one_stale_collector_does_not_hide_other_gpu_node(self):
        kube = Mock()
        kube.get.side_effect = [hardware.READER, '60', hardware.SENSOR, json.dumps(snapshot(90)),
                                hardware.SENSOR, json.dumps(snapshot())]
        reader, first, second = gpu.telemetry(kube)
        self.assertEqual([r.status for r in (reader, first, second)], ['ok', 'fail', 'ok'])
        self.assertIn('采样时间', first.detail)
        self.assertIn('支持至 CUDA 13.0', second.detail)
        self.assertIn('镜像 CUDA 12.8', second.detail)

    def test_unsupported_or_mixed_cards_and_malformed_driver(self):
        for key, value in [('driver_cuda', '12.7'), ('driver_cuda', 'broken'), ('compute_capability', '7.0'),
                           ('driver', '580.0'), ('driver', 'not a version')]:
            row = snapshot()
            row['gpus'][0]['details'][key] = value
            self.assertTrue(gpu.problem(row, 120), key)
        row = snapshot()
        row['gpus'][1]['index'] = 0
        self.assertTrue(gpu.problem(row, 120))
        self.assertGreater(gpu.cuda('12.10'), gpu.cuda('12.8'))
        self.assertTrue(gpu.problem(snapshot(-300), 120))

    def test_unreleased_binaries_and_missing_sample(self):
        kube = Mock()
        kube.get.side_effect = ['old', '', 'old', hardware.SENSOR, 'invalid-private-body']
        results = list(gpu.telemetry(kube))
        self.assertEqual([r.status for r in results], ['fail', 'fail', 'fail'])
        self.assertNotIn('private-body', results[-1].detail)

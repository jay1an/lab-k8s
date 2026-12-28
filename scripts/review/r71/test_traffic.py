"""Counter deltas and the current-user schedule, with no network or cron writes."""
from datetime import datetime, timezone
from pathlib import Path
import json
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from r75 import traffic, schedule


class Traffic(unittest.TestCase):
    def test_scope_and_freshness(self):
        def pod(uid, app='coder-workspace', owner='a'):
            labels = {'app': app, 'lab.example/owner-id': owner, 'lab.example/workspace-id': 'b',
                      'lab.example/managed-by': 'lab-runtime'}
            return dict(metadata=dict(namespace='coder-u-a', uid=uid, labels=labels),
                        spec=dict(nodeName='lab-t4-01'), status=dict(phase='Running'))

        def net(uid, at=100):
            return dict(podRef=dict(namespace='coder-u-a', uid=uid), network=dict(
                time=datetime.fromtimestamp(at, timezone.utc).isoformat(), rxBytes=23, txBytes=47))

        pods = [pod('valid'), pod('other', owner='b'), pod('job', app='training'), pod('stale')]
        stats = [net('valid'), net('job'), net('other'), net('stale', 1)]
        count, samples, homes = traffic.counters(pods, lambda node: stats, 100)
        self.assertEqual(homes, [])
        self.assertEqual(count, 2)
        self.assertEqual(list(samples.values()), [(100, 23, 47)])
        self.assertNotIn('valid', samples)

    def test_inode_pressure_is_separate_from_free_bytes(self):
        item = dict(name='home', pvcRef=dict(name='home-a', namespace='coder-u-a'),
                    time='1970-01-01T00:01:40Z', availableBytes=90, capacityBytes=100,
                    inodesFree=1, inodes=100)
        pod = dict(podRef=dict(namespace='coder-u-a'), volume=[item])
        self.assertEqual(traffic.home_space(pod, 100), (90, 1))
        self.assertIsNone(traffic.home_space(pod, 400))
        item['pvcRef']['name'] = 'exchange-a'
        self.assertIsNone(traffic.home_space(pod, 100))

    def test_deltas_reset_gap_rotation_and_expiry(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'db'
            with sqlite3.connect(path) as db:
                traffic.record(db, 100, 1, {'a': (100, 0, 11)})
                traffic.record(db, 160, 2, {'a': (160, 7500000, 71), 'b': (160, 50, 50)})
                db.commit()
                data = traffic.summary(path, 161)
                self.assertEqual((data['down_mbps'], data['paired'], data['last_24h']['tx_bytes']), (1, 1, 60))
                self.assertFalse(traffic.summary(path, 400)['fresh'])
                traffic.record(db, 220, 2, {'a': (220, 1, 2), 'b': (160, 50, 50)})
                traffic.record(db, 500, 1, {'a': (500, 500, 600)})
                db.commit()
                self.assertEqual(traffic.summary(path, 501)['last_24h']['rx_bytes'], 7500000)
                traffic.record(db, 9 * traffic.DAY, 0, {})
                self.assertEqual(db.execute('SELECT count(*) FROM totals').fetchone()[0], 1)
                self.assertEqual(db.execute('SELECT count(*) FROM last').fetchone()[0], 0)

    def test_empty_day_is_unavailable_not_zero(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'db'
            with sqlite3.connect(path) as db:
                traffic.record(db, 100, 0, {})
            for at, reason in [(100 + traffic.DAY, '过期'), (50, '时钟')]:
                summary = traffic.summary(path, at)
                with patch.object(traffic, 'summary', return_value=summary):
                    lines = []
                    self.assertEqual(traffic.report(False, lines.append), 1)
                    self.assertIn(reason, '\n'.join(lines))
                    self.assertIn('无采样记录', '\n'.join(lines))
                    self.assertNotIn('0.00 MiB', '\n'.join(lines))
                    result = []
                    self.assertEqual(traffic.report(True, result.append), 1)
                    self.assertIsNone(json.loads(result[0])['last_24h']['rx_bytes'])
            with sqlite3.connect(path) as db:
                db.execute('DELETE FROM space')
            with self.assertRaises(ValueError):
                traffic.summary(path, 101)

    def test_preserve_existing_cron(self):
        original = b'# reminder\n1 2 * * * /bin/true\n'
        enabled = schedule.updated(original, True)
        self.assertTrue(enabled.startswith(original))
        self.assertEqual(schedule.updated(enabled, True), enabled)
        self.assertEqual(schedule.updated(enabled, False), original)
        with self.assertRaises(ValueError):
            schedule.updated(enabled + enabled, False)

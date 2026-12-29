"""Counter deltas and the current-user schedule, with no network or cron writes."""
from datetime import datetime, timezone
from pathlib import Path
import json
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from r75 import traffic, schedule


def pod(uid, app='coder-workspace', owner='a', node='lab-t4-01', namespace='coder-u-a'):
    labels = {'app': app, 'lab.example/owner-id': owner, 'lab.example/workspace-id': 'b',
              'lab.example/managed-by': 'lab-runtime'}
    return dict(metadata=dict(namespace=namespace, uid=uid, labels=labels),
                spec=dict(nodeName=node), status=dict(phase='Running'))


def net(uid, at=100):
    return dict(podRef=dict(namespace='coder-u-a', uid=uid), network=dict(
        time=datetime.fromtimestamp(at, timezone.utc).isoformat(), rxBytes=23, txBytes=47))


class Traffic(unittest.TestCase):
    def test_scope_and_freshness(self):
        pods = [pod('valid'), pod('other', owner='b'), pod('job', app='training'), pod('stale')]
        stats = [net('valid'), net('job'), net('other'), net('stale', 1)]
        count, samples, homes = traffic.counters(pods, lambda node: stats, 100)
        self.assertEqual(homes, [None])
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

    def test_bad_counter_or_volume_only_drops_its_own_observation(self):
        pods = [pod('valid'), pod('other')]
        for invalid in ({'txBytes': None}, {'rxBytes': True}, {'rxBytes': 2**63}, {'txBytes': '1'},
                        {'time': 'bad'}, {'time': '1970-01-01T00:01:40'}, {'time': '1970-01-01T00:01:46Z'}):
            with self.subTest(invalid=invalid):
                broken = net('other')
                broken['network'].update(invalid)
                valid = dict(net('valid'), volume=3)
                count, measurements, homes = traffic.counters(pods, lambda _: [None, {}, broken, valid], 100)
                self.assertEqual((count, len(measurements), homes), (2, 1, [None]))

    def test_missing_node_and_shared_home_preserve_known_alerts(self):
        from lab_health import local

        pods = [pod('first'), pod('second'), pod('third', owner='b', namespace='coder-u-b', node='lab-t4-02')]

        def stats(node):
            if node.endswith('02'):
                raise subprocess.TimeoutExpired('kubectl', 7)
            mount = dict(name='home', pvcRef=dict(name='home-a', namespace='coder-u-a'),
                         time='1970-01-01T00:01:40Z', availableBytes=1, capacityBytes=100,
                         inodesFree=91, inodes=100)
            return [dict(net('first'), volume=[mount]),
                    dict(net('second'), volume=[dict(mount, availableBytes=80, inodesFree=2)])]

        with TemporaryDirectory() as folder:
            path = Path(folder) / 'rates'
            with sqlite3.connect(path) as db:
                traffic.record(db, 100, *traffic.counters(pods, stats, 100))
            summary = traffic.summary(path, 101)
            self.assertEqual(summary['sampled'], 2)
            self.assertEqual(summary['space'], dict(homes=1, expected=2, low_bytes=1, low_inodes=1))
            self.assertIsNone(summary['last_24h']['rx_bytes'])
            self.assertIsNone(summary['down_mbps'])
            with patch.object(traffic, 'summary', return_value=summary):
                net_result, space = local.traffic()
                self.assertEqual((net_result.status, space.status), ('warn', 'warn'))
                self.assertIn('1/2', space.detail)
                self.assertIn('文件索引 1', space.detail)
                lines = []
                self.assertEqual(traffic.report(False, lines.append), 1)
                self.assertIn('缺少可比计数', '\n'.join(lines))
                self.assertNotIn('0.00 MiB', '\n'.join(lines))

    def test_missing_and_out_of_order_counters_recover_without_double_counting(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'rates'
            with sqlite3.connect(path) as db:
                traffic.record(db, 100, 1, {'a': (100, 1000, 50)})
                traffic.record(db, 160, 1, {})
                traffic.record(db, 220, 1, {'a': (220, 1600, 110)})
                traffic.record(db, 280, 1, {'a': (210, 1300, 80)})
                traffic.record(db, 340, 1, {'a': (340, 1800, 120)})
            day = traffic.summary(path, 350)['last_24h']
            self.assertEqual((day['samples'], day['partial'], day['measured_samples']), (5, 3, 2))
            self.assertEqual((day['rx_bytes'], day['tx_bytes']), (800, 70))

    def test_legacy_writer_does_not_inherit_last_coverage(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'rates'
            with sqlite3.connect(path) as db:
                traffic.record(db, 100, 1, {}, [None])
                db.execute('DELETE FROM space')
                db.execute('INSERT INTO space VALUES (1,0,0)')
                db.execute('INSERT INTO totals VALUES (160,1,1,1,15,6,0.2,0.1)')
            self.assertIsNone(traffic.summary(path, 161)['space']['expected'])
            with sqlite3.connect(path) as db:
                db.execute('DROP TABLE home_coverage')
            self.assertEqual(traffic.summary(path, 161)['space']['homes'], 1)

    def test_check_never_writes_and_older_collectors_cannot_overwrite_latest(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'rates'
            observations = [((at, 1, {'a': (at, 10, 7)}, [(61, 70)]), lambda: (set(), 0, {}))
                            for at in (160, 160, 160, 100)]
            save = self.enterContext(patch.object(traffic.disk_projection, 'save'))
            with patch.object(traffic, 'DATABASE', path), patch.object(traffic, 'collect', side_effect=observations):
                traffic.sample(check=True)
                save.assert_not_called()
                self.assertFalse(path.exists())
                with patch.object(traffic.os, 'umask'):
                    for _ in range(3):
                        traffic.sample()
                save.assert_called_once()
            day = traffic.summary(path, 161)
            self.assertEqual(day['age_seconds'], 1)
            self.assertEqual(day['last_24h']['samples'], 1)


class SamplerDeployment(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.script = self.folder / 'traffic.py'
        self.script.write_text('previous')
        self.entry = schedule.updated(b'# keep\n', True)
        self.enterContext(patch.object(schedule, 'DIR', self.folder))
        self.enterContext(patch.object(schedule, 'SCRIPT', self.script))
        self.read = self.enterContext(patch.object(schedule, 'read_cron', return_value=self.entry))
        self.command = self.enterContext(patch.object(schedule.subprocess, 'run'))

    def test_candidate_verified_before_switch_without_installing_a_schedule(self):
        schedule.deploy_sampler(self.entry, require_installed=True)
        self.command.assert_called_once()
        self.assertEqual(self.command.call_args.args[0][-1], '--check')
        self.assertEqual(self.script.read_bytes(), schedule.sampler_bytes())
        self.assertIn(Path(traffic.__file__).read_bytes(), self.script.read_bytes())

    def test_missing_schedule_changed_schedule_or_failed_probe_retains_original(self):
        with self.assertRaisesRegex(RuntimeError, 'installed'):
            schedule.deploy_sampler(b'', require_installed=True)
        self.command.assert_not_called()
        self.read.return_value = b'changed'
        with self.assertRaisesRegex(RuntimeError, 'schedule changed'):
            schedule.deploy_sampler(self.entry, require_installed=True)
        self.command.side_effect = subprocess.CalledProcessError(1, 'candidate')
        with self.assertRaises(subprocess.CalledProcessError):
            schedule.deploy_sampler(self.entry, require_installed=True)
        self.assertEqual(self.script.read_text(), 'previous')
        self.assertEqual(list(self.folder.iterdir()), [self.script])

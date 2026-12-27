"""Control-node and compute disk warnings against synthetic, in-memory kubelet samples."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from lab_health import filesystems as fs, local


def sample(age=10, **changes):
    when = datetime.now(timezone.utc) - timedelta(seconds=age)
    result = dict(
        time=when.isoformat(),
        capacityBytes=1024 * fs.GIB,
        availableBytes=340 * fs.GIB,
        usedBytes=660 * fs.GIB,
        inodes=1000,
        inodesFree=950,
    )
    result.update(changes)
    return result


def summary(node=fs.SERVICE_NODE):
    pods = []
    for (ns, app, mount), (claim, _) in fs.MOUNTS.items():
        volume = sample(99, name=mount, pvcRef={'name': claim, 'namespace': ns})
        pods.append({'podRef': {'namespace': ns, 'name': app}, 'volume': [volume]})
    pods.append(
        {'podRef': {'name': 'student-private', 'namespace': 'elsewhere'}, 'volume': [{'name': 'data'}]}
    )
    return {'node': {'nodeName': node, 'fs': sample()}, 'pods': pods}


class Filesystems(unittest.TestCase):
    def test_usable_and_reserved_blocks(self):
        size = fs.reading(sample())
        self.assertEqual(size.used_percent, 66)
        self.assertEqual(size.inode_percent, 95)
        self.assertEqual(size.status, 'ok')
        for free, level in [(100, 'ok'), (99, 'warn'), (50, 'warn'), (49, 'fail'), (0, 'fail')]:
            self.assertEqual(fs.reading(sample(inodesFree=free)).status, level)
        self.assertEqual(fs.reading(sample(availableBytes=20 * fs.GIB, usedBytes=0)).status, 'warn')

    def test_invalid_stale_and_future_measurements(self):
        for stats in (
            sample(91),
            sample(-10),
            sample(time=''),
            sample(capacityBytes=0),
            sample(usedBytes=-1),
            sample(inodesFree=-1),
            sample(inodesFree=True),
            sample(inodesFree=1001),
            sample(inodes=0),
            sample(availableBytes=390 * fs.GIB),
        ):
            with self.assertRaises(ValueError):
                fs.reading(stats)
        self.assertEqual(fs.reading(sample(120), volume=True).status, 'ok')
        with self.assertRaises(ValueError):
            fs.reading(sample(181), volume=True)

    def test_each_mount_checked_without_adding_repeated_capacity(self):
        pods = summary()['pods']
        row = fs.service_mounts(pods)
        self.assertEqual(row.status, 'ok')
        self.assertIn('340 GiB', row.detail)
        self.assertNotIn('student-private', row.detail)
        pods[0]['volume'][0].update(availableBytes=180 * fs.GIB)
        self.assertEqual(fs.service_mounts(pods).status, 'warn')
        pods[2]['volume'][0].update(inodesFree=10)
        row = fs.service_mounts(pods)
        self.assertEqual(row.status, 'fail')
        self.assertIn('平台数据库', row.detail)
        self.assertIn('网盘数据库', row.detail)
        self.assertIn('1%', row.detail)

    def test_missing_invalid_or_unknown_volume_does_not_hide_low_space(self):
        for change in ('absent', 'changed', 'repeat', 'expired'):
            pods = summary()['pods']
            pods[2]['volume'][0].update(availableBytes=0)
            if change == 'absent':
                pods[0]['volume'] = []
            elif change == 'changed':
                pods[0]['volume'][0]['pvcRef']['namespace'] = 'unrelated'
            elif change == 'repeat':
                pods.append(pods[0])
            else:
                pods[0]['volume'][0]['time'] = sample(240)['time']
            row = fs.service_mounts(pods)
            self.assertEqual(row.status, 'fail')
            self.assertIn('0 GiB', row.detail)
            self.assertIn('平台数据库', row.detail)
            self.assertNotIn('unrelated', row.detail)

    def test_only_approved_nodes_and_other_results_survive_failure(self):
        offline = sorted(fs.COMPUTE)[0]
        calls = []

        def raw(path):
            calls.append(path)
            name = path.split('/')[4]
            if name == offline:
                raise RuntimeError('do-not-expose')
            return json.dumps(summary(name))

        rows = list(fs.remote(Mock(raw=raw)))
        self.assertEqual({r.key for r in rows if r.status != 'ok'}, {'node_fs_' + offline})
        self.assertNotIn('do-not-expose', repr(rows))
        self.assertEqual(
            calls,
            [
                '/api/v1/nodes/' + name + '/proxy/stats/summary'
                for name in [fs.SERVICE_NODE, *sorted(fs.COMPUTE)]
            ],
        )
        self.assertEqual(len(rows), len(calls) + 1)

    def test_wrong_host_is_not_a_fresh_sample(self):
        kube = Mock()
        kube.raw.return_value = json.dumps(summary('other'))
        self.assertTrue(all(row.status == 'fail' for row in fs.remote(kube)))

    def test_data_mount_disappearing_never_reports_the_system_disk_twice(self):
        for link, mounted in [(False, False), (True, True), (False, True)]:
            with (
                self.subTest(link=link, mounted=mounted),
                patch.object(local.os.path, 'islink', return_value=link),
                patch.object(local.os.path, 'ismount', return_value=mounted),
                patch.object(local.os, 'stat', return_value=Mock(st_dev=4)),
                patch.object(local.shutil, 'disk_usage') as usage,
            ):
                self.assertEqual(local.disk(Path('/data'), 'data', '数据盘').status, 'fail')
                usage.assert_not_called()

    def test_stat_failure_is_local_to_that_partition(self):
        with patch.object(local, 'disk', side_effect=OSError('private path')):
            rows = list(local.local_disks())
        self.assertEqual([r.key for r in rows], ['root', 'data'])
        self.assertTrue(all(row.status == 'fail' and 'private path' not in row.detail for row in rows))

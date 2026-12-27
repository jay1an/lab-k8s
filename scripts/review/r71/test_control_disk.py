"""Existing sysstat samples compared against synthetic etcd events. No host access."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from lab_health import control, etcd_log, disk

END = datetime(2026, 12, 23, 0, 10, tzinfo=timezone.utc)
STEP = timedelta(minutes=10)
HEADER = '# hostname;interval;timestamp;DEV;wkB/s;await\n'


def row(seconds='600', host=control.NODE, dev='nvme0n1', rate='2048', wait='5.1', end=END):
    return f'{host};{seconds};{end:%Y-%m-%d %H:%M:%S} UTC;{dev};{rate};{wait}\n'


class DiskComparison(unittest.TestCase):
    def test_local_utc_records_only_for_the_etcd_device(self):
        records = HEADER + row() + row(host='other') + row(dev='sda') + row(wait='inf') + row(rate='-1')
        records += row(seconds='0') + row(seconds='bad') + row().replace('UTC', 'local') + row(wait='nan')
        records += row().replace(';5.1', '')
        (sample,) = disk.samples(records, control.NODE, 'nvme0n1')
        self.assertEqual(sample, disk.Sample(END, 600, 2, 5.1))
        self.assertEqual(sample.start, END - STEP)

    def test_use_interval_ends_and_count_a_sample_once_across_several_syncs(self):
        quiet = disk.Sample(END + STEP, 600, 0.5, 0.9)
        first = disk.Sample(END, 600, 10, 5.03)
        later = disk.Sample(END + 2 * STEP, 600, 4, 6.40)
        syncs = [END - timedelta(seconds=1), END, END, later.end]
        state, text = disk.compare([later, quiet, first, first], syncs, 'test-disk')
        self.assertEqual(state, 'ok')
        self.assertIn('4/4', text)
        self.assertIn('有慢同步的 2 段，写入 7.00 MiB/s，等待 5.715 ms', text)
        self.assertIn('未记录慢同步的 1 段，写入 0.50 MiB/s', text)

    def test_no_imputed_slow_sync_in_a_gap_or_after_last_sample(self):
        first = disk.Sample(END, 600, 1, 1)
        last = disk.Sample(END + 2 * STEP, 600, 2, 2)
        state, text = disk.compare([first, last], [first.start, END, END + STEP, END + 3 * STEP], 'disk')
        self.assertEqual(state, 'warn')
        self.assertIn('1/4', text)
        self.assertIn('首段起点 12-23 08:00:00 UTC+8 及此前，有 1 次未覆盖', text)
        self.assertIn('采样空档 12-23 08:10:00 至 12-23 08:20:00 UTC+8，有 1 次未覆盖', text)
        self.assertIn('末段结束 12-23 08:30:00 UTC+8 之后，有 1 次未覆盖', text)
        self.assertEqual(disk.compare([], [], 'disk')[0], 'warn')
        self.assertIn('日志未记录慢同步', disk.compare([first], [], 'disk')[1])

    def test_midnight_utc_gap_is_one_interval_and_never_borrows_adjacent_samples(self):
        first = disk.Sample(END - 2 * STEP, 600, 0, 0)
        last = disk.Sample(END, 600, 2, 1)
        missing = [first.end + timedelta(seconds=11), last.start - timedelta(minutes=4)]
        status, detail = disk.compare([last, first], [], 'disk',
                                      apply_times=[last.end, *missing, first.end], slowest=missing[1])
        self.assertEqual(status, 'warn')
        self.assertIn('应用请求延迟匹配 2/4 条', detail)
        self.assertIn('采样空档 12-23 07:50:00 至 12-23 08:00:00 UTC+8，有 2 条未覆盖', detail)
        self.assertIn('有应用请求延迟的 2 段', detail)
        self.assertIn('最慢应用请求缺少对应分段', detail)
        self.assertEqual(disk.compare([first], [], 'disk', slowest=last.end)[0], 'warn')

    def test_many_gaps_are_bounded_and_reported_chronologically(self):
        rows = [disk.Sample(END + i * STEP, 300, 1, 1) for i in range(6)]
        events = [sample.start for sample in rows[:0:-1]]
        state, text = disk.compare(rows, events, 'disk')
        self.assertEqual(state, 'warn')
        self.assertEqual(text.count('采样空档'), 3)
        self.assertIn('另有 2 处未覆盖', text)
        self.assertLess(text.index('08:10:00'), text.index('08:30:00'))

    def test_read_pressure_accompanies_delayed_applies_without_slow_sync(self):
        header = HEADER.rstrip() + ';rkB/s\n'
        data = header + row().strip() + ';262144\n' + row(end=END + STEP).strip() + ';256\n'
        samples = list(disk.samples(data, control.NODE, 'nvme0n1'))
        state, text = disk.compare(samples, [], 'drive', apply_times=[END, END, END - timedelta(seconds=1)])
        self.assertEqual(state, 'ok')
        self.assertIn('日志未记录慢同步', text)
        self.assertIn('应用请求延迟匹配 3/3 条', text)
        self.assertIn('有应用请求延迟的 1 段', text)
        self.assertIn('读取 256.00 MiB/s', text)
        self.assertIn('读取 0.25 MiB/s', text)

    def test_worst_event_requires_an_exact_sample_not_the_nearest(self):
        rows = [disk.Sample(END, 600, 1, 2, 250), disk.Sample(END + 2 * STEP, 600, 1, 2, 0.0001)]
        state, text = disk.compare(rows, [], 'dev', apply_times=[END], slowest=END)
        self.assertEqual(state, 'ok')
        self.assertIn('最慢应用请求落在截至 12-23 08:10:00 UTC+8 的 1 段', text)
        self.assertIn('读取 <0.01 MiB/s', text)
        state, text = disk.compare(rows, [], 'dev', apply_times=[END + STEP], slowest=END + STEP)
        self.assertEqual(state, 'warn')
        self.assertIn('最慢应用请求缺少对应分段', text)

    def test_missing_read_throughput_never_looks_like_low_io(self):
        header = HEADER.rstrip() + ';rkB/s\n'
        for invalid in ['NaN', 'inf', '-9', 'invalid', '']:
            data = header + row().strip() + ';' + invalid + '\n'
            records = list(disk.samples(data, control.NODE, 'nvme0n1'))
            self.assertEqual(len(records), 1)
            self.assertIsNone(records[0].read)
            _, text = disk.compare(records, [END], 'disk')
            self.assertIn('读取速率缺失', text)
            self.assertNotIn('读取 0.00', text)

    def test_only_full_intervals_from_both_days(self):
        text = HEADER + row(end=END - STEP) + row() + row(end=END + STEP)
        with (
            patch.object(Path, 'is_file', return_value=True),
            patch.object(disk.subprocess, 'check_output', return_value=text) as read,
        ):
            records = list(disk.history(control.NODE, 'nvme0n1', END - STEP - timedelta(seconds=5), END))
        self.assertEqual(
            {call.args[0][2] for call in read.call_args_list},
            {'/var/log/sysstat/sa22', '/var/log/sysstat/sa23'},
        )
        self.assertEqual({s.end for s in records}, {END})

    def test_only_opt_in_reads_disk_and_only_event_times_are_sent(self):
        lines = [
            json.dumps({'ts': (END - STEP).isoformat(), 'msg': 'apply request took too long'}),
            json.dumps({'ts': END.isoformat(), 'msg': 'slow fdatasync', 'took': '2s', 'detail': 'omitted'}),
        ]
        with patch.object(disk, 'summary') as summary:
            normal = list(etcd_log.summary(lines, END))
            summary.assert_not_called()
            extended = list(etcd_log.summary(lines, END, disk_node=control.NODE))
            summary.assert_called_once_with(
                control.NODE, END - STEP, END, [END], apply_times=[END - STEP], slowest=None
            )
        self.assertEqual(extended[:-1], normal)
        self.assertNotIn('omitted', str(extended))

    def test_disk_receives_peak_delay_time_even_if_the_log_is_unordered(self):
        lines = [
            json.dumps({'ts': END.isoformat(), 'msg': 'apply request took too long', 'took': '321ms'}),
            json.dumps(
                {'ts': (END - STEP).isoformat(), 'msg': 'apply request took too long', 'took': '2.1s'}
            ),
        ]
        with patch.object(disk, 'summary') as summary:
            list(etcd_log.summary(lines, END, disk_node=control.NODE))
            self.assertEqual(summary.call_args.kwargs['slowest'], END - STEP)

    def test_missing_tools_or_wrong_host_do_not_hide_service_results(self):
        with (
            patch.object(disk.socket, 'gethostname', return_value='other'),
            patch.object(disk, 'device') as device,
        ):
            self.assertEqual(disk.summary(control.NODE, END, END, []).status, 'warn')
            device.assert_not_called()
        with (
            patch.object(disk.socket, 'gethostname', return_value=control.NODE),
            patch.object(disk, 'device', side_effect=OSError('private details')),
        ):
            result = disk.summary(control.NODE, END, END, [])
            self.assertEqual(result.status, 'warn')
            self.assertNotIn('private details', str(result))

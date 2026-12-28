"""Keep request text out of diagnostics, including malformed and partial events."""

import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from lab_health import etcd_log

NOW = datetime(2026, 12, 23, 21, 5, tzinfo=timezone.utc)
LIST = 'key:"/registry/configmaps/" range_end:"/registry/configmaps0" limit:10000'
SIZES = 'range_response_count:201 size:125829120'


def row(request=LIST, response=SIZES, **overrides):
    event = dict(
        ts=(NOW - timedelta(seconds=5)).isoformat(),
        msg='apply request took too long',
        prefix='read-only range ',
        took='150ms',
        request=request,
        response=response,
    )
    return json.dumps({**event, **overrides})


class SlowReadSummary(unittest.TestCase):
    def latency(self, *records):
        results = list(etcd_log.summary(records, NOW))
        self.assertEqual(
            [r.key for r in results], ['etcd.sample', 'etcd.sync', 'etcd.latency', 'etcd.transport']
        )
        self.assertNotIn('private', repr(results))
        self.assertNotIn('/registry', repr(results))
        return results[2]

    def test_counts_read_only_and_summarizes_only_the_largest_full_list(self):
        sample = self.latency(
            row('key:"/registry/configmaps/private/item"'),
            row('key:"/registry/configmaps/private/" range_end:"/registry/configmaps/private0"'),
            row('private', prefix=''),
            row(LIST, 'range_response_count:222 size:2097152', took='200ms'),
            NOW.isoformat() + ' ' + row(),
            row(ts=(NOW - timedelta(days=2)).isoformat()),
        )
        self.assertEqual(sample.status, 'warn')
        self.assertIn('应用请求延迟 5 次', sample.detail)
        self.assertIn('只读范围查询 4 次', sample.detail)
        self.assertIn('跨命名空间列举 ConfigMap 2 次', sample.detail)
        self.assertIn('最大响应 120.0 MiB，201 项', sample.detail)
        self.assertNotIn('222 项', sample.detail)

    def test_latest_global_page_is_separate_from_the_maximum(self):
        sample = self.latency(
            row(LIST, 'range_response_count:189 size:77594624', ts=NOW.isoformat()),
            row(ts=(NOW - timedelta(hours=9)).isoformat()),
            row(request='private'),
        )
        self.assertIn('最大响应 120.0 MiB，201 项', sample.detail)
        self.assertIn('最近的全局慢读 12-24 05:05:00 UTC+8，响应 74.0 MiB，189 项', sample.detail)

    def test_same_maximum_does_not_repeat_the_size(self):
        sample = self.latency(row(), row(ts=NOW.isoformat()))
        self.assertEqual(sample.detail.count('120.0 MiB'), 1)
        self.assertIn('与已记录的最大响应相同', sample.detail)

    def test_unknown_or_tied_latest_page_is_not_replaced_by_an_older_one(self):
        for latest in ([row(response='private', ts=NOW.isoformat())],
                       [row(), row(response='range_response_count:2 size:2048')]):
            sample = self.latency(row(ts=(NOW - timedelta(hours=8)).isoformat()), *latest)
            self.assertIn('最大响应 120.0 MiB，201 项', sample.detail)
            self.assertIn('无法确定单次响应大小', sample.detail)

    def test_bad_or_non_list_text_never_becomes_a_recognized_list(self):
        sample = self.latency(
            row('private ' + LIST),
            row(LIST.replace('configmaps0', 'private')),
            row(LIST.replace('configmaps/', 'configmaps/private/')),
            row('key:"/registry/configmaps/"'),
            row([LIST]),
            row(prefix=['read-only range ']),
            row(prefix='private read-only range'),
        )
        self.assertIn('应用请求延迟 7 次', sample.detail)
        self.assertIn('只读范围查询 5 次', sample.detail)
        self.assertNotIn('ConfigMap', sample.detail)
        self.assertNotIn('MiB', sample.detail)

    def test_untrusted_sizes_cannot_inject_text_or_hide_the_slow_event(self):
        bad = [
            SIZES + ' private',
            'range_response_count:20 size:-1',
            'size:1',
            'range_response_count:8 size:' + '9' * 5000,
            ['private'],
            None,
        ]
        sample = self.latency(*(row(response=invalid) for invalid in bad))
        self.assertIn('跨命名空间列举 ConfigMap 6 次', sample.detail)
        self.assertNotIn('MiB', sample.detail)
        self.assertEqual(sample.status, 'warn')

    def test_partly_available_sizes_do_not_count_as_full_coverage(self):
        sample = self.latency(row(), row(response='private'), row(request=LIST + ' ' + ('x' * 1200)))
        self.assertIn(
            '跨命名空间列举 ConfigMap 2 次（1 次可核对，最大响应 120.0 MiB，201 项）', sample.detail
        )

    def test_unrelated_events_do_not_add_diagnostics(self):
        sample = self.latency(row(msg='other'), row(prefix='', request='private'))
        self.assertNotIn('只读范围查询', sample.detail)
        self.assertNotIn('ConfigMap', sample.detail)


class SampleLogWindow(unittest.TestCase):
    def compare(self, lines, *, delta=0, elapsed=45):
        end = NOW - timedelta(seconds=4)
        window = etcd_log.Interval(end - timedelta(seconds=45), end, elapsed, delta)
        rows = list(etcd_log.summary(lines, NOW, interval=window))
        self.assertNotIn('private', str(rows))
        return next(r for r in rows if r.key == 'etcd.interval_log')

    def test_half_open_bounds_and_unsorted_records_ignore_old_and_late_reads(self):
        events = [
            row(ts=(NOW - timedelta(seconds=4)).isoformat(), took='0.37s'),
            row(ts=(NOW - timedelta(seconds=49)).isoformat(), took='7s'),
            row(ts=NOW.isoformat(), took='4s'),
            row(ts=(NOW - timedelta(seconds=9)).isoformat(), msg='finished scheduled compaction', took='2s'),
            row(ts=(NOW - timedelta(seconds=10)).isoformat(), request='private', took='0.4s'),
        ]
        report = self.compare(events, delta=2)
        self.assertEqual(report.status, 'warn')
        self.assertIn('计数增加 2 次，日志记录 2 条', report.detail)
        self.assertIn('最慢 400 ms', report.detail)
        self.assertIn('重叠 1 条', report.detail)
        self.assertIn('只读范围查询 2 次，跨命名空间列举 ConfigMap 1 次', report.detail)
        self.assertIn('120.0 MiB，201 项', report.detail)
        self.assertNotIn('条数不一致', report.detail)

    def test_quiet_interval_does_not_repeat_an_old_warning(self):
        result = self.compare([row(ts=(NOW - timedelta(minutes=40)).isoformat())])
        self.assertEqual(result.status, 'ok')
        self.assertNotIn('ConfigMap', result.detail)
        self.assertIn('计数增加 0 次，日志记录 0 条', result.detail)

    def test_logging_delays_and_malformed_data_are_not_zero(self):
        for lines in ([], ['private'], [row(ts=(NOW - timedelta(hours=1)).isoformat())]):
            result = self.compare(lines, delta=2)
            self.assertEqual(result.status, 'warn')
            self.assertIn('条数不一致', result.detail)
            self.assertIn('计数增加 2 次，日志记录 0 条', result.detail)
        result = self.compare([row(response='private', took='private'), 'private'])
        self.assertIn('部分耗时无法解析', result.detail)
        self.assertIn('日志不完整', result.detail)
        self.assertIn('条数不一致', result.detail)
        self.assertNotIn('MiB', result.detail)

    def test_clock_jump_preserves_counters_without_claiming_a_match(self):
        report = self.compare([row()], elapsed=62, delta=1)
        self.assertEqual(report.status, 'warn')
        self.assertIn('未对照', report.detail)
        self.assertNotIn('ConfigMap', report.detail)

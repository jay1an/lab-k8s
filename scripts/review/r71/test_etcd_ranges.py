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

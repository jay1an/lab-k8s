"""Status-only control-plane tests, with synthetic times and local fixtures."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from lab_health import control, etcd_log

NOW = datetime(2026, 12, 23, 21, 5, tzinfo=timezone.utc)
RECENT = (NOW - timedelta(minutes=23)).isoformat()
OLD = (NOW - timedelta(hours=5)).isoformat()


def nodes():
    return [[c + '-' + control.NODE, 'true', ''] for c in control.COMPONENTS]


class Readiness(unittest.TestCase):
    def test_complete_current_status_does_not_clear_recent_warning(self):
        kube = Mock()
        kube.rows.return_value = nodes()
        kube.rows.return_value[2][2] = RECENT
        live, restarts = control.components(kube, NOW)
        self.assertEqual((live.status, restarts.status), ('ok', 'warn'))
        self.assertIn('kube-scheduler', restarts.detail)
        kube.rows.return_value[2][2] = OLD
        self.assertEqual(list(control.components(kube, NOW))[1].status, 'ok')

    def test_missing_or_not_ready(self):
        kube = Mock()
        kube.rows.return_value = nodes()[1:]
        kube.rows.return_value[-1][1] = 'false'
        (state,) = control.components(kube, NOW)
        self.assertEqual(state.status, 'fail')
        self.assertIn('etcd', state.detail)
        self.assertIn('kube-apiserver', state.detail)

    def test_aggregate_and_legacy_event_times(self):
        kube = Mock()
        for row in ([RECENT, OLD, OLD, OLD], ['', RECENT, OLD, OLD], ['', '', RECENT, OLD]):
            kube.rows.return_value = [row]
            (event,) = control.probes(kube, NOW)
            self.assertEqual(event.status, 'warn')
            self.assertIn('23 分钟', event.detail)
        kube.rows.return_value = [['', OLD, '', OLD]]
        self.assertEqual(next(control.probes(kube, NOW)).status, 'ok')
        kube.rows.return_value = [['', 'broken', '', '']]
        self.assertEqual(next(control.probes(kube, NOW)).status, 'warn')

    def test_doctor_reads_no_logs_and_survives_failed_readyz(self):
        kube = Mock()
        kube.raw.side_effect = RuntimeError('sensitive diagnostic detail')
        kube.rows.side_effect = [nodes(), []]
        results = list(control.health(kube))
        self.assertEqual([r.status for r in results], ['fail', 'ok', 'ok', 'ok'])
        self.assertNotIn('sensitive', str(results))
        kube.etcd_lines.assert_not_called()

    def test_log_summary_is_bounded_to_numbers_and_times(self):
        kube = Mock()
        kube.rows.side_effect = [nodes(), []]
        kube.raw.return_value = 'ok'
        recent = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        earlier = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
        kube.etcd_lines.return_value = [
            json.dumps(dict(ts=recent, msg='slow fdatasync', took='2.15s', field='private line')),
            json.dumps(dict(ts=recent, msg='apply request took too long', request='private request')),
            json.dumps(dict(ts=earlier, msg='waiting for ReadIndex response took too long, retrying')),
            json.dumps(dict(ts=earlier, msg='slow fdatasync', took='unknown')),
            'not JSON, private line',
        ]
        sample, sync, delay, transport = list(control.health(kube, details=True))[-4:]
        self.assertEqual(transport.status, 'ok')
        kube.etcd_lines.assert_called_once_with(etcd_log.LOG_LIMIT)
        self.assertNotIn('private', str([sample, sync, delay]))
        self.assertEqual((sample.status, sync.status, delay.status), ('warn', 'warn', 'warn'))
        self.assertIn('跳过 1 行', sample.detail)
        self.assertIn('慢同步 2 次，最慢 2150 ms', sync.detail)
        self.assertIn('无法解析', sync.detail)
        self.assertIn('重试 1 次', delay.detail)
        self.assertIn('延迟 1 次', delay.detail)

    def test_latest_delays_use_check_time_and_local_zone(self):
        cutoff = (NOW - timedelta(hours=1)).isoformat()
        rows = [
            json.dumps(dict(ts=RECENT, msg='slow fdatasync', took='160ms')),
            json.dumps(dict(ts=cutoff, msg='slow fdatasync', took='100ms')),
            json.dumps(dict(ts=OLD, msg='slow fdatasync', took='1.2s')),
            json.dumps(dict(ts=OLD, msg='apply request took too long')),
        ]
        sample, sync, latency, _ = etcd_log.summary(rows, NOW)
        self.assertEqual(sample.status, 'ok')
        self.assertIn('最慢 1200 ms', sync.detail)
        self.assertIn('近一小时 2 次，最近 12-24 04:42:00 UTC+8', sync.detail)
        self.assertIn('读索引超时重试 0 次，应用请求延迟 1 次（近一小时 0 次', latency.detail)
        # The recent count must decay even with no newer routine log entry.
        _, quiet, _, _ = etcd_log.summary(rows, NOW + timedelta(hours=2))
        self.assertIn('近一小时 0 次', quiet.detail)
        self.assertEqual(quiet.status, 'warn')

    def test_apply_timing_counts_only_exact_recent_compaction_overlaps(self):
        def event(seconds, message, took='120ms'):
            stamp = (NOW - timedelta(seconds=seconds)).isoformat()
            return json.dumps(dict(ts=stamp, msg=message, took=took, request='private request'))

        apply = 'apply request took too long'
        compact = 'finished scheduled compaction'
        rows = [
            event(10.5, apply),
            event(10.1, apply),
            event(10.9, apply),
            event(19.5, apply),
            event(3601, apply),
            event(10.1, compact, '400ms'),
            event(10, compact, '0.5s'),
            event(18, compact, 'unknown'),
            event(17, compact, '9' * 400 + 's'),
        ]
        _, _, delay, _ = etcd_log.summary(rows, NOW)
        self.assertIn('近一小时的 4 条延迟记录分布在 2 个时点', delay.detail)
        self.assertIn('其中 2 条与定期压缩时段重叠', delay.detail)
        self.assertNotIn('private', delay.detail)
        _, _, no_window, _ = etcd_log.summary([event(4, apply)], NOW)
        self.assertNotIn('重叠', no_window.detail)

    def test_latest_compaction_is_distinct_from_peak_and_from_last_delayed_request(self):
        def event(age, kind, duration):
            return json.dumps(
                {
                    'ts': (NOW - timedelta(seconds=age)).isoformat(),
                    'msg': kind,
                    'took': duration,
                    'request': 'private payload',
                }
            )

        compact = 'finished scheduled compaction'
        delayed = 'apply request took too long'
        rows = [
            event(35, compact, '85ms'),
            event(3601, compact, '90s'),
            event(500, delayed, '15.8s'),
            event(500, compact, '1m0.05s'),
            event(200, delayed, '200ms'),
            event(10, compact, 'incorrect'),
        ]
        result = list(etcd_log.summary(rows, NOW))
        text = result[2].detail
        self.assertIn('最近 12-24 05:01:40 UTC+8，耗时 200 ms', text)
        self.assertIn('近一小时 2 次定期压缩', text)
        self.assertIn('最近 05:04:25 用时 85 ms', text)
        self.assertIn('最慢 04:56:40 用时 60050 ms', text)
        self.assertIn('其中 1 条与定期压缩时段重叠', text)
        self.assertIn('另有 1 条压缩耗时无法解析', text)
        self.assertNotIn('private', str(result))

    def test_unbounded_or_incomplete_durations_are_not_treated_as_samples(self):
        for text in ['1m20', 'inf', 'NaN', '-1s', '9' * 400 + 's', '10ms xyz', '3m1m']:
            self.assertIsNone(etcd_log.duration_ms(text))
        self.assertEqual(etcd_log.duration_ms('1m2.5s'), 62500)
        self.assertEqual(etcd_log.duration_ms('1h1m2.5s'), 3662500)
        self.assertEqual(etcd_log.duration_ms('820ns'), 0.00082)

    def test_unknown_or_future_timestamps_are_not_recent(self):
        rows = [
            json.dumps(dict(ts=OLD, msg='routine')),
            json.dumps(dict(ts=(NOW + timedelta(minutes=2)).isoformat(), msg='slow fdatasync')),
            json.dumps(dict(ts=NOW.replace(tzinfo=None).isoformat(), msg='slow fdatasync')),
        ]
        sample, sync, _, _ = etcd_log.summary(rows, NOW)
        self.assertEqual(sample.status, 'warn')
        self.assertIn('跳过 2 行', sample.detail)
        self.assertEqual(sync.detail, '慢同步 0 次')

    def test_mixed_formats_use_container_time_for_grpc_without_disclosing_messages(self):
        warning = (
            '2026/12/23 04:12:09 WARNING: [core] grpc: transport failed, connection error private text'
        )
        rows = [
            OLD + ' ' + json.dumps(dict(ts=OLD, msg='apply request took too long', took='3s')),
            RECENT + ' ' + json.dumps(dict(ts=RECENT, msg='apply request took too long', took='230ms')),
            OLD + ' ' + warning,
            '2026-12-23T20:42:00.000001247Z ' + warning,
        ]
        results = list(etcd_log.summary(rows, NOW))
        sample, _, delay, transport = results
        self.assertEqual(sample.status, 'ok')
        self.assertIn('4 条有效记录', sample.detail)
        self.assertNotIn('private', str(results))
        self.assertIn('最慢 3000 ms，近一小时最慢 230 ms', delay.detail)
        self.assertEqual(transport.status, 'warn')
        self.assertIn('连接告警 2 条（近一小时 1 次，最近 12-24 04:42:00 UTC+8', transport.detail)
        self.assertEqual(next(etcd_log.summary(rows[-1:], NOW)).status, 'warn')

    def test_old_rows_and_ambiguous_text_are_not_silently_assigned_a_time_zone(self):
        old = (NOW - timedelta(hours=25)).isoformat()
        rows = [
            json.dumps(dict(ts=RECENT, msg='routine')),
            json.dumps(dict(ts=old, msg='slow fdatasync', took='9s')),
            '2026/12/23 04:12:09 WARNING: [core] grpc: transport connection error',
            RECENT + ' 2026/12/23 04:12:09 WARNING: [core] unrelated warning',
        ]
        sample, sync, _, transport = etcd_log.summary(rows, NOW)
        self.assertIn('跳过 3 行', sample.detail)
        self.assertEqual((sync.status, transport.status), ('ok', 'ok'))

    def test_empty_sample_and_duration_units(self):
        self.assertEqual(next(etcd_log.summary([])).status, 'warn')
        self.assertEqual(etcd_log.duration_ms('1.3ms'), 1.3)
        self.assertEqual(etcd_log.duration_ms('1300µs'), 1.3)
        self.assertIsNone(etcd_log.duration_ms(None))
        rows = [json.dumps(dict(ts=OLD, msg='routine'))]
        self.assertEqual({r.status for r in etcd_log.summary(rows, NOW)}, {'ok'})

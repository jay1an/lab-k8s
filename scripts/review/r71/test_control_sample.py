"""Synthetic snapshots only. Never contact a real metrics listener."""

import io
from contextlib import redirect_stderr
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import labctl
from lab_health import cluster, control_sample as sample

NODE = 'lab-control-01'


def api(**codes):
    rows = ['process_start_time_seconds 30', 'irrelevant_metric 123']
    for code, n in codes.items():
        rows.append(
            f'apiserver_request_total{{verb="GET",code="{code}",resource="private",dry_run="",subresource=""}} {n}'
        )
    return '\n'.join(rows)


def etcd(**values):
    data = {key: 1 for key in sample.COUNTERS}
    data.update({key: 0 for key in sample.GAUGES})
    data.update(
        {
            sample.START: '1.2334e+06',
            sample.WAL + '_count': 100,
            sample.BACKEND + '_count': 250,
            'etcd_server_has_leader': 1,
            'etcd_server_quota_backend_bytes': '2.0e+09',
            'etcd_mvcc_db_total_size_in_bytes': 300_000_000,
            'etcd_mvcc_db_total_size_in_use_in_bytes': 140_000_000,
            'etcd_server_proposals_committed_total': 250,
            'etcd_server_proposals_failed_total': 130,
            'etcd_server_slow_apply_total': 90,
        }
    )
    data.update(values)
    return '\n'.join(f'{key} {val}' for key, val in data.items())


def later(first, **deltas):
    updated = first.counts.copy()
    for key, delta in deltas.items():
        updated[key] += delta
    return replace(first, when=first.when + 60.2, counts=updated)


class SampleIntegration(unittest.TestCase):
    def test_disk_window_reuses_existing_interval_without_extra_api_requests(self):
        kube = Mock()
        kube.raw.side_effect = [api(**{'200': 3}), api(**{'200': 5, '503': 1})]
        first = sample.parse(etcd(), api=False)
        disk = sample.Result('control.disk_build', '构建盘', 'warn', '挂载缺失')
        with (
            patch.object(sample.socket, 'gethostname', return_value=NODE),
            patch.object(sample, 'local_metrics', side_effect=[first, later(first)]),
            patch('lab_health.disk_window.collect', return_value=[disk]) as read_disks,
            patch.object(sample.time, 'sleep') as wait,
        ):
            results = {r.key: r for r in sample.collect(kube, NODE, 60, disk=True)}
        wait.assert_not_called()
        read_disks.assert_called_once_with(60)
        self.assertEqual(kube.raw.call_args_list, [call('/metrics')] * 2)
        self.assertEqual(results['control.disk_build'], disk)
        self.assertIn('5xx 1 次', results['control.requests'].detail)
        self.assertIn('etcd.interval', results)

    def inspect(self, *, restarted=False, api_available=True):
        now = datetime.now(timezone.utc)
        first = replace(sample.parse(etcd(), api=False), captured=now - timedelta(seconds=68))
        last = later(first, etcd_server_slow_apply_total=1, etcd_server_proposals_committed_total=2)
        last = replace(last, captured=now - timedelta(seconds=8), start=first.start + int(restarted))
        kube = Mock()
        kube.raw.side_effect = [api(**{'200': 2}), api(**{'200': 5}), 'ok'] if api_available else OSError('private')
        kube.rows.return_value = []
        kube.etcd_lines.return_value = [
            json.dumps(dict(ts=(now - timedelta(seconds=seconds)).isoformat(),
                            msg='apply request took too long', took=duration, request='private'))
            for seconds, duration in ((65, '201ms'), (2, '5s'), (90, '15s'))
        ]
        with (
            patch.object(cluster, 'Cluster', return_value=kube),
            patch.object(cluster.network, 'health', return_value=[]),
            patch.object(sample.time, 'sleep') as wait,
            patch.object(sample.socket, 'gethostname', return_value=NODE),
            patch.object(sample, 'local_metrics', side_effect=[first, last]),
        ):
            result = {item.key: item for item in cluster.cluster(control_only=True, sample=60)}
        self.assertNotIn('private', str(result))
        wait.assert_called_once_with(60)
        kube.etcd_lines.assert_called_once()
        return result

    def test_metric_window_survives_late_log_fetch_and_unrelated_api_failure(self):
        for available in (True, False):
            results = self.inspect(api_available=available)
            self.assertIn('最慢 201 ms', results['etcd.interval_log'].detail)
            self.assertIn('最慢 15000 ms', results['etcd.latency'].detail)
            self.assertEqual(results['control.requests'].status, 'ok' if available else 'warn')

    def test_restart_does_not_match_logs_to_invalid_counters(self):
        results = self.inspect(restarted=True)
        self.assertNotIn('etcd.interval_log', results)
        self.assertEqual(results['etcd.interval'].status, 'warn')
        self.assertIn('最慢 15000 ms', results['etcd.latency'].detail)


class Deltas(unittest.TestCase):
    def test_cumulative_history_is_not_a_new_failure(self):
        first = sample.parse(etcd(), api=False)
        last = later(first, etcd_server_proposals_committed_total=7)
        result = sample.etcd_changes(first, last)
        self.assertEqual(result.status, 'ok')
        self.assertIn('60.2 秒提交 7 次，失败 0 次，应用慢 0 次', result.detail)
        self.assertIn('库大小占配额 15.0%', result.detail)
        self.assertIn('已分配 286.1 MiB，实际使用 133.5 MiB', result.detail)
        with self.assertRaisesRegex(ValueError, 'inconsistent'):
            sample.parse(etcd(etcd_mvcc_db_total_size_in_use_in_bytes=300_000_001), api=False)

    def test_gauges_and_buckets_use_different_semantics(self):
        first = sample.parse(etcd(), api=False)
        last = later(
            first,
            etcd_server_proposals_committed_total=8,
            **{sample.WAL + '_count': 15, sample.WAL + sample.BUCKET: 12},
        )
        last = replace(last, gauges={**last.gauges, 'etcd_server_proposals_pending': 3})
        result = sample.etcd_changes(first, last)
        self.assertEqual(result.status, 'warn')
        self.assertIn('日志同步 15 次，其中 3 次超过 128 ms', result.detail)
        self.assertIn('待提交 3', result.detail)
        for gauge in ('etcd_server_has_leader', 'etcd_server_quota_backend_bytes'):
            bad = replace(
                last, gauges={**last.gauges, gauge: 0 if gauge.endswith('leader') else 300_000_000}
            )
            self.assertEqual(sample.etcd_changes(first, bad).status, 'fail')

    def test_idle_or_stalled_counters_are_not_evidence_of_success(self):
        first = sample.parse(etcd(), api=False)
        self.assertEqual(sample.etcd_changes(first, later(first)).status, 'warn')
        requests = sample.parse(api(**{'200': 1}), api=True)
        self.assertEqual(sample.api_changes(requests, later(requests)).status, 'warn')

    def test_restart_clock_reset_and_skew_discard_interval(self):
        first = sample.parse(etcd(), api=False)
        for bad in (
            replace(first, start=2),
            replace(first, when=first.when - 100),
            later(first, etcd_server_slow_apply_total=-1),
            later(first, **{sample.WAL + sample.BUCKET: 1}),
        ):
            with self.assertRaises(ValueError):
                sample.etcd_changes(first, bad)

    def test_new_response_series_counted_and_old_error_not_repeated(self):
        first = sample.parse(api(**{'200': 100, '502': 25}), api=True)
        last = sample.parse(api(**{'200': 103, '502': 25, '500': 2, '429': 1, '0': 3}), api=True)
        result = sample.api_changes(first, last)
        self.assertEqual(result.status, 'warn')
        self.assertIn('新增 9 次，5xx 2 次，429 限流 1 次', result.detail)
        self.assertNotIn('private', str(result))
        for bad in ({'200': 200}, {'200': 99, '502': 30}):
            with self.assertRaises(ValueError):
                sample.api_changes(first, sample.parse(api(**bad), api=True))

    def test_bad_or_missing_metrics_do_not_report_zeros(self):
        for invalid in (
            '',
            etcd().replace('1.2334e+06', 'NaN'),
            etcd().replace('2.0e+09', '0'),
            etcd().replace('etcd_server_has_leader 1', 'etcd_server_has_leader 1.1'),
            etcd().replace(sample.WAL, 'other'),
            etcd() + '\n' + etcd(),
        ):
            with self.assertRaises(ValueError):
                sample.parse(invalid, api=False)
        for invalid in (api(), api(**{'400': 'inf'}), api(**{'bad': 3}), api(**{'503': -1})):
            with self.assertRaises(ValueError):
                sample.parse(invalid, api=True)

    def test_write_projection_distinguishes_real_changes_and_previews(self):
        first = sample.parse(api(**{'200': 2}), api=True)
        rows = [
            ('APPLY', 'networkpolicies', '200', '', '', 20),
            ('PATCH', 'serviceaccounts', '200', '', '', 5),
            ('PATCH', 'limitranges', '200', 'All', '', 10),
            ('PUT', 'persistentvolumes', '403', '', '', 3),
            ('PUT', 'persistentvolumes', '403', 'All', '', 7),
            ('PUT', 'persistentvolumes', '403', '', 'status', 1),
            ('PUT', 'leases', '200', '', '', 4),
            ('GET', 'private', '403', '', '', 4),
        ]
        text = api(**{'200': 4}) + ''.join(
            f'\napiserver_request_total{{resource="{res}",verb="{verb}",code="{code}",'
            f'subresource="{sub}",dry_run="{dry}"}} {count}'
            for verb, res, code, dry, sub, count in rows
        )
        last = sample.parse(text, api=True)
        result = sample.api_changes(first, last)
        self.assertEqual(result.status, 'warn')
        self.assertIn('实际写请求 33 次，其中常用配置应用 25 次，卷更新被拒 3 次', result.detail)
        self.assertNotIn('private', str(result))
        missing = text.replace('verb="PUT",', '')
        result = sample.api_changes(first, sample.parse(missing, api=True))
        self.assertIn('未分类', result.detail)
        self.assertNotIn('被拒 0 次', result.detail)


class Sampling(unittest.TestCase):
    @patch.object(sample.http.client, 'HTTPConnection')
    def test_loopback_only_with_timeout_payload_bound_and_no_redirect(self, connection):
        conn = connection.return_value
        reply = conn.getresponse.return_value.__enter__.return_value
        reply.length = 0
        reply.status = 200
        reply.read.return_value = etcd().encode()
        sample.local_metrics()
        connection.assert_called_once_with('127.0.0.1', 2381, timeout=4)
        conn.request.assert_called_once_with('GET', '/metrics')
        reply.read.assert_called_once_with(sample.MAX_BYTES + 1)
        reply.length = 1
        with self.assertRaises(ValueError):
            sample.local_metrics()
        reply.length = 0
        reply.read.return_value = b'x' * (sample.MAX_BYTES + 1)
        with self.assertRaises(ValueError):
            sample.local_metrics()
        reply.status = 302
        with self.assertRaises(ValueError):
            sample.local_metrics()
        self.assertEqual(conn.close.call_count, 4)

    @patch.object(sample.time, 'sleep')
    @patch.object(sample, 'local_metrics')
    @patch.object(sample.socket, 'gethostname')
    def test_wrong_machine_and_incomplete_source_isolation(self, host, local, sleep):
        kube = Mock()
        host.return_value = 'other'
        self.assertEqual(next(sample.collect(kube, NODE, 30)).status, 'warn')
        local.assert_not_called()
        kube.raw.assert_not_called()
        sleep.assert_not_called()
        host.return_value = NODE
        local.side_effect = RuntimeError('private')
        kube.raw.side_effect = [api(**{'200': 40}), api(**{'200': 45})]
        results = list(sample.collect(kube, NODE, 30))
        self.assertNotIn('private', str(results))
        self.assertEqual([r.status for r in results], ['warn', 'ok'])
        self.assertIn('新增 5 次', results[1].detail)
        sleep.assert_called_once_with(30)
        self.assertEqual(kube.raw.call_args_list, [call('/metrics')] * 2)
        kube.raw.side_effect = [api(**{'200': 40}), OSError('private')]
        results = list(sample.collect(kube, NODE, 30))
        self.assertNotIn('private', str(results))
        self.assertIn('未计算差值', results[1].detail)
        sleep.reset_mock()
        kube.raw.side_effect = RuntimeError('private')
        self.assertEqual([r.status for r in sample.collect(kube, NODE, 30)], ['warn', 'warn'])
        sleep.assert_not_called()

    @patch.object(labctl, 'cluster')
    def test_cli_opt_in_and_bounded(self, cluster):
        for mode, n in [('doctor', '30'), ('control', '-1'), ('control', '9'), ('control', '601')]:
            with patch.object(sys, 'argv', ['labctl.py', mode, '--sample', n]):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    labctl.main()
        cluster.assert_not_called()
        with patch.object(sys, 'argv', ['labctl.py', 'control', '--disk', '--sample', '15']):
            with patch.object(labctl, 'output'):
                labctl.main()
        cluster.assert_called_once_with(control_only=True, disk=True, sample=15, student_cache=False)


if __name__ == '__main__':
    unittest.main()

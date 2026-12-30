"""Keep cache checks and storage object reads out of incoming request totals."""

import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from lab_health import control_sample as sample


def lists(scope, n, *, group='', verb='LIST', code='200'):
    return (
        f'apiserver_request_total{{code="{code}",dry_run="",group="{group}",'
        f'resource="configmaps",scope="{scope}",subresource="",verb="{verb}"}} {n}'
    )


def checks(n, *, status='success', resource='configmaps'):
    return (
        f'apiserver_storage_consistency_checks_total{{resource="{resource}",status="{status}",group=""}} {n}'
    )


def fetched(n):
    return f'apiserver_storage_list_fetched_objects_total{{group="",resource="configmaps"}} {n}'


def read(*rows):
    return sample.parse('\n'.join(('process_start_time_seconds 30', *rows)), api=True)


class ConfigMapReads(unittest.TestCase):
    objects = 'apiserver_resource_objects{group="",resource="configmaps"} '
    size = 'apiserver_resource_size_estimate_bytes{resource="configmaps",group=""} '

    def test_estimate_can_decrease_without_resetting_request_totals(self):
        first = read(lists('namespace', 7), self.objects + '240', self.size + '93000000')
        last = read(lists('namespace', 9), self.size + '6.7108864e+07', self.objects + '230',
                    self.size.replace('group=""', 'group="custom"') + '345')
        report = sample.api_changes(first, last)
        self.assertIn('新增 2 次', report.detail)
        self.assertIn('最近估算为 230 项、64.0 MiB', report.detail)
        self.assertNotIn('存储层累计读取', report.detail)
        self.assertEqual(report.status, 'ok')

    def test_bad_or_incomplete_estimate_never_hides_real_errors(self):
        first = read(lists('namespace', 3))
        for row in ([], [self.size + '-1'], [self.size + 'NaN'], [self.size + '4', self.size + '5'],
                    [self.size + '0'], [self.size.replace('configmaps', 'other') + '55']):
            last = read(lists('namespace', 4), lists('namespace', 1, code='503'), self.objects + '2', *row)
            report = sample.api_changes(first, last)
            self.assertEqual(report.status, 'warn')
            self.assertIn('5xx 1 次', report.detail)
            self.assertNotIn('最近估算', report.detail)

    def test_collection_reuses_the_request_snapshots(self):
        kube = Mock()
        kube.raw.side_effect = [
            '\n'.join(('process_start_time_seconds 30', lists('cluster', 1), checks(3), fetched(1))),
            '\n'.join(('process_start_time_seconds 30', lists('cluster', 2), checks(4), fetched(308))),
        ]
        with (
            patch.object(sample.socket, 'gethostname', return_value='test-node'),
            patch.object(sample, 'local_metrics', side_effect=OSError),
            patch.object(sample.time, 'sleep') as wait,
        ):
            etcd, api = sample.collect(kube, 'test-node', 60)
        self.assertEqual(etcd.status, 'warn')
        self.assertEqual(api.status, 'ok')
        self.assertIn('存储层累计读取 307 项', api.detail)
        self.assertEqual(kube.mock_calls, [call.raw('/metrics'), call.raw('/metrics')])
        wait.assert_called_once_with(60)

    def test_separates_whole_cluster_namespace_and_internal_checks(self):
        first = read(lists('cluster', 3), lists('namespace', 17), checks(3033), fetched(500483))
        last = read(
            lists('cluster', 3),
            lists('namespace', 19),
            lists('cluster', 7, verb='WATCH'),
            lists('cluster', 1, group='private'),
            checks(3034),
            checks(8, resource='secrets'),
            fetched(500790),
        )
        result = sample.api_changes(first, last)
        self.assertEqual(result.status, 'ok')
        self.assertIn('新增 10 次', result.detail)
        self.assertIn('ConfigMap 列举全局 0 次、按命名空间 2 次', result.detail)
        self.assertIn('存储层累计读取 307 项', result.detail)
        self.assertIn('缓存核对成功 1 次', result.detail)
        self.assertNotIn('private', str(result))
        self.assertNotIn('secrets', str(result))

    def test_incoming_lists_do_not_imply_a_storage_read(self):
        first = read(lists('namespace', 3), checks(8), fetched(24))
        last = read(lists('namespace', 4), lists('cluster', 1), checks(8), fetched(24))
        result = sample.api_changes(first, last)
        self.assertEqual(result.status, 'ok')
        self.assertIn('全局 1 次、按命名空间 1 次', result.detail)
        self.assertIn('存储层累计读取 0 项', result.detail)
        self.assertIn('缓存核对成功 0 次', result.detail)

    def test_only_new_failures_warn_even_without_any_http_errors(self):
        old = [checks(8), checks(1, status='failure'), fetched(24)]
        first = read(lists('namespace', 3), *old)
        last = read(lists('namespace', 4), *old)
        self.assertEqual(sample.api_changes(first, last).status, 'ok')
        failed = read(
            lists('namespace', 5),
            checks(9),
            checks(2, status='failure'),
            checks(2, status='error'),
            fetched(25),
        )
        result = sample.api_changes(last, failed)
        self.assertEqual(result.status, 'warn')
        self.assertIn('缓存核对成功 1 次、不一致 1 次、出错 2 次', result.detail)
        self.assertIn('新增 1 次，5xx 0 次', result.detail)

    def test_unavailable_storage_series_preserve_http_warnings(self):
        first = read(lists('cluster', 1), checks(39), fetched(24))
        for rows in (
            [],
            [checks(41)],
            [checks(38), fetched(34)],
            [checks(41), fetched(23)],
            [checks(41), fetched(34), fetched(67)],
            [checks(41), fetched('NaN')],
            [checks(41), fetched(34), checks(8, status='private')],
        ):
            with self.subTest(rows=rows):
                last = read(lists('cluster', 2), lists('cluster', 1, code='500'), *rows)
                result = sample.api_changes(first, last)
                self.assertEqual(result.status, 'warn')
                self.assertIn('新增 2 次，5xx 1 次', result.detail)
                self.assertIn('全局 2 次', result.detail)
                self.assertIn('存储与缓存指标不完整', result.detail)
                self.assertNotIn('成功 0 次', result.detail)
                self.assertNotIn('private', str(result))

    def test_absent_optional_counters_and_unknown_scope_are_not_measured_zeros(self):
        first = read(lists('namespace', 2))
        result = sample.api_changes(first, read(lists('namespace', 3)))
        self.assertEqual(result.status, 'ok')
        self.assertIn('按命名空间 1 次', result.detail)
        self.assertNotIn('缓存核对', result.detail)
        last = read(lists('namespace', 2), lists('hidden', 1))
        result = sample.api_changes(first, last)
        self.assertEqual(result.status, 'warn')
        self.assertIn('ConfigMap 列举范围不明', result.detail)
        self.assertNotIn('全局 0 次', result.detail)
        self.assertNotIn('hidden', str(result))

    def test_incomplete_list_labels_never_certify_zero_global_reads(self):
        first = read(lists('namespace', 0), checks(1), fetched(10))
        for malformed in (
            lists('cluster', 1).replace('dry_run="",', ''),
            lists('cluster', 1).replace(',verb="LIST"', ''),
            lists('cluster', 1).replace('group="",', 'group="",group="private",'),
        ):
            with self.subTest(malformed=malformed):
                self.assertNotEqual(malformed, lists('cluster', 1))
                last = read(lists('namespace', 0), malformed, checks(2), fetched(24))
                result = sample.api_changes(first, last)
                self.assertEqual(result.status, 'warn')
                self.assertIn('ConfigMap 列举范围不明', result.detail)
                self.assertNotIn('全局 0 次', result.detail)
                self.assertNotIn('private', result.detail)

    def test_metric_loss_or_appearance_requires_a_full_interval(self):
        missing = read(lists('cluster', 1))
        available = read(lists('cluster', 2), checks(71), fetched(1024))
        lost = read(lists('cluster', 3))
        for start, end in ((missing, available), (available, lost)):
            result = sample.api_changes(start, end)
            self.assertEqual(result.status, 'warn')
            self.assertIn('存储与缓存指标不完整', result.detail)
            self.assertIn('全局 1 次', result.detail)
            self.assertNotIn('1024', result.detail)

    def test_storage_counters_alone_do_not_prove_http_metrics_exist(self):
        with self.assertRaises(ValueError):
            read(checks(1), fetched(1))

"""Break down the same HTTP counts. No new metric or object requests."""

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from lab_health import control_sample as sample


def requests(resource, verb, n, group='', *, status=200, dry='', sub=''):
    return (
        f'apiserver_request_total{{group="{group}",resource="{resource}",verb="{verb}",'
        f'code="{status}",dry_run="{dry}",subresource="{sub}"}} {n}'
    )


def latency(verb, counts, resource='pods', *, dry='', sub='', reversed_order=False):
    labels = [f'verb="{verb}"', f'resource="{resource}"', f'subresource="{sub}"', f'dry_run="{dry}"']
    for bound, count in zip(('0.1', '1', '+Inf'), counts):
        fields = [*labels, f'le="{bound}"']
        if reversed_order:
            fields.reverse()
        yield 'apiserver_request_duration_seconds_bucket{' + ','.join(fields) + '} ' + str(count)


def snapshot(*rows):
    return '\n'.join(['process_start_time_seconds 17', *rows])


class ControlTraffic(unittest.TestCase):
    def inspect(self, first, last):
        kube = Mock()
        kube.raw.side_effect = [first, last]
        with (patch.object(sample.socket, 'gethostname', return_value='test-node'),
              patch.object(sample, 'local_metrics', side_effect=OSError),
              patch.object(sample.time, 'sleep')):
            results = {r.key: r for r in sample.collect(kube, 'test-node', 60)}
        self.assertEqual(kube.mock_calls, [call.raw('/metrics'), call.raw('/metrics')])
        return results

    def test_latency_is_per_resource_and_independent_of_label_order_and_other_requests(self):
        first = snapshot(requests('pods', 'GET', 17), *latency('GET', (8, 12, 17)))
        last = snapshot(requests('pods', 'GET', 21), *latency('GET', (10, 15, 21), reversed_order=True),
                        *latency('LIST', (8, 10, 10)), *latency('APPLY', (6, 7, 7)),
                        *latency('DELETE', (2, 3, 3), 'jobs'), *latency('WATCH', (0, 0, 200)),
                        *latency('CONNECT', (0, 0, 65)), *latency('POST', (0, 0, 21), dry='All'),
                        *latency('GET', (0, 0, 15), sub='log'), *latency('GET', (0, 0, 13), ''))
        result = self.inspect(first, last)['control.latency']
        self.assertEqual(result.status, 'warn')
        self.assertIn('读 14 次，超过 100 ms 的有 4 次，其中超过 1 秒的有 1 次', result.detail)
        self.assertIn('写 10 次，超过 100 ms 的有 2 次，其中超过 1 秒的有 0 次', result.detail)

    def test_fast_requests_and_unsupported_optional_histogram(self):
        one, two = requests('pods', 'GET', 1), requests('pods', 'GET', 2)
        self.assertNotIn('control.latency', self.inspect(snapshot(one), snapshot(two)))
        prior = snapshot(one, *latency('GET', (1, 1, 1)))
        current = snapshot(two, *latency('GET', (2, 2, 2)))
        result = self.inspect(prior, current)['control.latency']
        self.assertEqual(result.status, 'ok')
        self.assertIn('读 1 次', result.detail)
        self.assertNotIn('写 ', result.detail)
        missing = self.inspect(prior, snapshot(two))['control.latency']
        self.assertEqual(missing.status, 'warn')

    def test_inconsistent_latency_never_hides_api_errors_or_exposes_labels(self):
        first = snapshot(requests('pods', 'GET', 15), *latency('GET', (3, 5, 8)))
        valid = list(latency('GET', (4, 6, 9)))
        for rows in [
            valid[:-1], [*valid, valid[0]], list(latency('GET', (2, 4, 7))),
            list(latency('GET', (5, 6, 9))),  # decreasing noncumulative bin
            list(latency('GET', (2, 9, 7))), list(latency('GET', (3, 6, 8.5))),
            list(latency('GET', (4, 9, 12), 'internal-label')),
            [*latency('GET', (3, 5, 7)), *latency('GET', (100, 200, 300), 'internal-label')],
            [row.replace('subresource=', 'unknown=') for row in valid],
        ]:
            with self.subTest(rows=rows):
                last = snapshot(requests('pods', 'GET', 15), requests('pods', 'GET', 1, status=503), *rows)
                results = self.inspect(first, last)
                self.assertIn('5xx 1 次', results['control.requests'].detail)
                warning = results['control.latency']
                self.assertEqual(warning.status, 'warn')
                self.assertIn('未计算', warning.detail)
                self.assertNotIn('internal-label', warning.detail)

    def test_misses_are_part_of_named_reads_and_increments_are_per_window(self):
        first = snapshot(requests('namespaces', 'GET', 22),
                         requests('recurringjobs', 'GET', 200, 'longhorn.io', status=404))
        last = snapshot(requests('namespaces', 'GET', 25), requests('namespaces', 'LIST', 4),
                        requests('recurringjobs', 'GET', 206, 'longhorn.io', status=404),
                        requests('recurringjobs', 'GET', 1, 'longhorn.io'),
                        requests('recurringjobs', 'LIST', 4, 'longhorn.io'),
                        requests('persistentvolumes', 'GET', 9),
                        requests('persistentvolumeclaims', 'GET', 10))
        results = self.inspect(first, last)
        self.assertIn('新增 37 次', results['control.requests'].detail)
        activity = results['control.activity']
        self.assertEqual(activity.status, 'ok')
        self.assertIn('命名空间单查 3 次、列举 4 次', activity.detail)
        self.assertIn('备份计划单查 7 次（404 共 6 次）、列举 4 次', activity.detail)
        self.assertIn('卷单查 9 次、卷声明单查 10 次', activity.detail)

    def test_excludes_other_groups_subresources_watches_and_rehearsals(self):
        first = snapshot(requests('namespaces', 'GET', 0))
        group = 'crd.projectcalico.org'
        last = snapshot(requests('namespaces', 'GET', 0),
                        requests('namespaces', 'WATCH', 3), requests('namespaces', 'GET', 5, 'foreign'),
                        requests('recurringjobs', 'GET', 7, 'longhorn.io', sub='status'),
                        requests('bgpconfigurations', 'APPLY', 1, group),
                        requests('felixconfigurations', 'PATCH', 3, group),
                        requests('felixconfigurations', 'PATCH', 10, group, dry='All'),
                        requests('felixconfigurations', 'APPLY', 13, group, sub='status'),
                        requests('felixconfigurations', 'APPLY', 17, 'foreign'))
        result = self.inspect(first, last)['control.activity']
        self.assertEqual(result.detail, 'Calico 的 Felix 和 BGP 配置应用请求共 4 次')

    def test_only_standard_workload_lists_count_towards_inventory(self):
        base = requests('pods', 'LIST', 2)
        rows = [
            requests('pods', 'LIST', 6),
            requests('pods', 'GET', 7),
            requests('deployments', 'LIST', 17, 'apps', sub='scale'),
            requests('jobs', 'LIST', 9, 'other.io'),
            requests('jobs', 'WATCH', 9, 'batch'),
            requests('jobs', 'LIST', 3, 'batch'),
            requests('cronjobs', 'LIST', 1, 'batch'),
            *(requests(kind, 'LIST', 2, 'apps') for kind in
              ('deployments', 'replicasets', 'statefulsets', 'daemonsets')),
        ]
        result = self.inspect(snapshot(base), snapshot(*rows))['control.activity']
        self.assertEqual(result.detail, '全体客户端列举 Pod 4 次、六类工作负载控制器 12 次')

    def test_missing_optional_group_still_reports_http_failure(self):
        first = requests('namespaces', 'GET', 1)
        row = requests('recurringjobs', 'LIST', 2, status=503).replace('group="",', '')
        results = self.inspect(snapshot(first), snapshot(first, row))
        self.assertIn('5xx 2 次', results['control.requests'].detail)
        self.assertEqual(results['control.activity'].status, 'warn')
        self.assertNotIn('0 次', results['control.activity'].detail)

    def test_counter_reset_has_no_partial_activity(self):
        results = self.inspect(snapshot(requests('namespaces', 'GET', 3)),
                               snapshot(requests('namespaces', 'GET', 1)))
        self.assertEqual(results['control.requests'].status, 'warn')
        self.assertNotIn('control.activity', results)


if __name__ == '__main__':
    unittest.main()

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

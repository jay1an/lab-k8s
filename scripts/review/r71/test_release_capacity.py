"""Test the release budget with server-side table output, never real credentials."""

from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import release_cache as cache
import release_inventory as capacity
from lab_health import network

ACTIVE_POLICY = 'lab-policy-0123456789abcd'
NEXT_POLICY = 'lab-policy-123456789abcde'
ACTIVE_RUNTIME = 'lab-runtime-00000000000000'
PORTAL = 'portal-r110-aaaaaabbbbbb'


def table(*args):
    if '-o' in args or '--no-headers' not in args or args[:2] != ('get', 'configmaps'):
        raise AssertionError('unexpected release query')
    return {
        'lab-portal-candidate': PORTAL + '  3  2d\nkube-root-ca.crt   1  13d',
        'lab-resources': 'lab-resources-aaaaaaaaaaaaaa-00 1 5h',
        'lab-gpu-telemetry': 'collector-11111111111111-00 1 5h',
        'lab-runtime-system': ACTIVE_RUNTIME + '-00 1 2d\n',
        'lab-policy': ACTIVE_POLICY + '-00   1  24h\n' + ACTIVE_POLICY + '-01   1   3s',
    }[args[3]]


class ProgramBudget(unittest.TestCase):
    def package(self, key, parts):
        return Mock(app='lab-policy', ns='lab-policy', key=key, parts=[b'chunk'] * parts)

    def test_restore_and_dry_run_count_missing_parts_before_writing(self):
        for apply in (False, True):
            for key, n, allowed in [(ACTIVE_POLICY, 2, True), (ACTIVE_POLICY, 3, False), (NEXT_POLICY, 1, False)]:
                bundle = self.package(key, n)
                argv = ['release_cache.py', '--restore', 'offline.gz'] + (['--apply'] if apply else [])
                with (
                    self.subTest(apply=apply, key=key, parts=n),
                    tempfile.TemporaryDirectory() as directory,
                    patch.object(cache, 'TARGET', Path(directory)),
                    patch.object(cache, 'k', side_effect=table),
                    patch.object(cache, 'maintenance', return_value=nullcontext()),
                    patch.object(cache, 'restore_bundle', return_value=bundle),
                    patch.object(capacity, 'LIMIT_MIB', 2),
                    patch.object(sys, 'argv', argv),
                ):
                    if allowed:
                        cache.main()
                        bundle.install.assert_called_once_with(dry=not apply)
                    else:
                        with self.assertRaisesRegex(RuntimeError, 'release_cache'):
                            cache.main()
                        bundle.install.assert_not_called()

    def test_only_missing_parts_cost_space(self):
        with patch.object(capacity, 'LIMIT_MIB', 7):
            bundle = self.package(ACTIVE_POLICY, 5)
            capacity.install_program(table, bundle, dry=True)
            bundle.install.assert_called_once_with(dry=True)
            extra = self.package(ACTIVE_POLICY, 6)
            with self.assertRaisesRegex(RuntimeError, 'release_cache'):
                capacity.install_program(table, extra, dry=False)
            extra.install.assert_not_called()

    def test_namespaces_and_bundle_names_agree_before_reading_the_inventory(self):
        for field, wrong in [('ns', 'lab-resources'), ('key', ACTIVE_RUNTIME)]:
            bundle = self.package(ACTIVE_POLICY, 2)
            setattr(bundle, field, wrong)
            read = Mock(side_effect=AssertionError('unexpected cluster read'))
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'service'):
                capacity.install_program(read, bundle, dry=False)
            bundle.install.assert_not_called()


class Metadata(unittest.TestCase):
    def test_upper_bound_counts_missing_parts_and_preserves_existing(self):
        v = capacity.inspect(table)
        self.assertEqual(v.count, 5)
        self.assertEqual(v.upper_bound, 5 * capacity.chunk_size + capacity.MIB)
        self.assertEqual(v.growth('lab-resources-aaaaaaaaaaaaaa', 1), 0)
        self.assertEqual(v.growth('collector-11111111111111', 1), 0)
        self.assertEqual(v.growth('lab-resources-bbbbbbbbbbbbbb', 2), 2 * capacity.chunk_size)
        self.assertEqual(v.growth(ACTIVE_POLICY, 2), 0)
        self.assertEqual(v.growth(ACTIVE_POLICY, 3), capacity.chunk_size)
        self.assertEqual(v.growth(NEXT_POLICY, 3), 3 * capacity.chunk_size)
        self.assertEqual(v.growth(PORTAL, 1), 0)
        self.assertEqual(v.growth('portal-r115-ccccccdddddd', 1), capacity.MIB)

    def test_over_budget_never_prevents_using_installed_parts(self):
        with patch.object(capacity, 'LIMIT_MIB', 2):
            capacity.check_growth(table, ACTIVE_RUNTIME, 1)
            capacity.check_growth(table, PORTAL)
            with self.assertRaisesRegex(RuntimeError, 'release_cache'):
                capacity.check_growth(table, NEXT_POLICY, 1)
            with self.assertRaisesRegex(RuntimeError, 'release_cache'):
                capacity.check_growth(table, 'portal-r115-ccccccdddddd')

    def test_admission_uses_the_same_remaining_budget_as_the_operator(self):
        with patch.object(capacity, 'LIMIT_MIB', 7):
            view = capacity.inspect(table)
            self.assertEqual(view.remaining, 3 * capacity.chunk_size)
            capacity.check_growth(table, NEXT_POLICY, 3)
            with self.assertRaisesRegex(RuntimeError, '可新增 2.25 MiB'):
                capacity.check_growth(table, NEXT_POLICY, 4)

    def test_missing_duplicate_or_unrecognized_inventory_cannot_admit_growth(self):
        for line in (
            '',
            'irrelevant 1 9h',
            'partial metadata',
            table('get', 'configmaps', '-n', 'lab-policy', '--no-headers')
            + '\n'
            + ACTIVE_POLICY
            + '-01 1 4h',
        ):
            with self.assertRaises(ValueError):
                capacity.check_growth(lambda *args: line, NEXT_POLICY, 5)

    def test_pressure_warns_before_limit(self):
        for parts, status, left in ((144, 'ok', 48), (188, 'warn', 15), (208, 'warn', 0), (285, 'warn', 0)):
            mock = capacity.Inventory({'binary': set(range(parts))}, frozenset(map(str, range(36))))
            with patch.object(network, 'inspect', return_value=mock):
                (result,) = network.cache(Mock())
                self.assertEqual(result.status, status)
                self.assertIn('总上限 192 MiB', result.detail)
                self.assertIn(f'可新增 {left} MiB', result.detail)
                self.assertNotIn('新增版本预算 192', result.detail)


class Network(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.rows = [
            '',
            'tigera-operator-ef12-test',
            (self.now - timedelta(minutes=5)).isoformat(),
            '512Mi',
            'tigera-operator',
            'true',
            '1',
            'OOMKilled',
            (self.now - timedelta(minutes=10)).isoformat(),
        ]
        self.kube = Mock()
        self.kube.rows.return_value = [self.rows]
        self.kube.table.side_effect = table
        self.components = [
            {
                'metadata': {'name': name},
                'status': {
                    'conditions': [
                        {'type': key, 'status': 'True' if key == 'Available' else 'False'}
                        for key in ('Available', 'Degraded', 'Progressing')
                    ]
                },
            }
            for name in ('apiserver', 'calico', 'ippools', 'tiers')
        ]
        self.kube.get.return_value = {'items': self.components}

    def test_stale_green_conditions_do_not_hide_an_operator_outage(self):
        self.rows[5] = 'false'
        operator, calico, cache = network.health(self.kube)
        self.assertEqual((operator.status, calico.status, cache.status), ('fail', 'ok', 'ok'))
        self.assertIn('内存', operator.detail)

    def test_ready_operator_keeps_recent_restart_warning(self):
        self.assertEqual(next(network.operator(self.kube, self.now)).status, 'warn')
        self.rows[-1] = (self.now - timedelta(minutes=80)).isoformat()
        self.assertEqual(next(network.operator(self.kube, self.now)).status, 'ok')
        self.rows[-1] = 'invalid'
        self.assertEqual(next(network.operator(self.kube, self.now)).status, 'warn')
        self.rows[0] = self.now.isoformat()
        self.assertEqual(next(network.operator(self.kube, self.now)).status, 'fail')

    def test_stale_or_previous_process_reading_cannot_hide_memory_pressure(self):
        pod, start = self.rows[1:3]

        def reading(age, usage, limit='512Mi', *, name=pod, started=start):
            self.kube.raw.return_value = json.dumps(
                {
                    'timestamp': (self.now - timedelta(seconds=age)).isoformat(),
                    'metadata': {'name': name, 'namespace': 'tigera-operator'},
                    'containers': [{'name': 'tigera-operator', 'usage': {'memory': usage}}],
                }
            )
            return next(network.memory(self.kube, pod, started, limit, self.now))

        self.assertEqual(reading(16, '495852Ki').status, 'warn')
        self.assertEqual(reading(16, '495852Ki', '1Gi').status, 'ok')
        self.assertEqual(reading(19, '314572800').status, 'ok')
        for sample in (
            reading(120, '1Mi'),
            reading(-70, '1Mi'),
            reading(15, '1Mi', started=(self.now - timedelta(seconds=3)).isoformat()),
        ):
            self.assertEqual(sample.status, 'warn')
            self.assertNotIn('1 MiB', sample.detail)
        with self.assertRaises(ValueError):
            reading(1, '100Mi', name='another-controller')
        with self.assertRaises(ValueError):
            reading(1, '100Mi', '0')

    def test_missing_or_degraded_controller_is_not_healthy(self):
        self.components[0]['status']['conditions'][1]['status'] = 'True'
        self.assertEqual(next(network.controllers(self.kube)).status, 'fail')
        self.components.pop(0)
        self.assertEqual(next(network.controllers(self.kube)).status, 'fail')

    def test_aggregate_failures_never_expose_logs_or_mask_others(self):
        self.kube.rows.side_effect = ValueError('sensitive')
        self.kube.table.side_effect = ValueError('sensitive')
        results = list(network.health(self.kube))
        self.assertNotIn('sensitive', str(results))
        self.assertEqual([r.status for r in results], ['fail', 'ok', 'fail'])


if __name__ == '__main__':
    unittest.main()

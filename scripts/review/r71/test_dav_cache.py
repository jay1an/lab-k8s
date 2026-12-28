"""Student-sized release growth without querying ConfigMap data or touching users."""

from contextlib import redirect_stderr
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import labctl
from lab_health import dav_cache, network
from release_inventory import Inventory, MANAGED, MIB


def space(n):
    return f'coder-u-00000000-0000-0000-0000-{n:012x}'


def parts(key, size):
    return [f'{key}-{i:02d} 1 2h' for i in range(size)]


class DavCache(unittest.TestCase):
    def setUp(self):
        self.combined, n = dav_cache.bundle(False)
        self.projects, m = dav_cache.bundle(True)
        self.n, self.m = n, m
        self.programs = {
            space(1): parts(self.combined, n) + parts(self.projects, m),
            space(2): parts(self.combined, n),
            space(3): [],
        }
        self.kube = Mock()
        self.spaces = [['kube-system', 'system']] + [[name, name + '-uid'] for name in self.programs]
        self.kube.rows.return_value = self.spaces
        self.kube.table.side_effect = self.table
        self.view = Inventory({'service': set(range(5))}, frozenset({'portal'}))

    def table(self, *args):
        self.assertEqual(args, (
            'get', 'configmaps', '-n', args[3], '-l', MANAGED, '--no-headers', '--request-timeout=7s',
        ))
        return '\n'.join(self.programs[args[3]])

    def audit(self):
        with patch.object(network, 'inspect', return_value=self.view) as inspect:
            central, personal = network.cache(self.kube, student_cache=True)
        inspect.assert_called_once_with(self.kube.table)
        self.assertEqual(central.status, 'ok')
        self.assertNotIn('coder-u-', str(personal))
        self.assertEqual(personal.key, 'control.student_cache')
        return personal

    def test_repeated_programs_and_both_modes_per_namespace(self):
        original = self.view.remaining
        result = self.audit()
        self.assertEqual(result.status, 'ok')
        total = 2 * self.n + self.m
        self.assertIn(f'3 个空间中 2 个有副本，共 3 组 {total} 片', result.detail)
        self.assertIn(f'个人部分上界 {total * 0.75:g} MiB，含中心共 {4.75 + total * 0.75:g} MiB', result.detail)
        self.assertEqual(self.kube.table.call_count, 3)
        self.kube.rows.assert_called_with('namespaces', ['.metadata.name', '.metadata.uid'])
        self.kube.get.assert_not_called()
        self.assertEqual(self.view.remaining, original)

    def test_partial_and_old_bundles_count_only_observed_parts(self):
        self.programs[space(1)].pop()
        self.programs[space(2)] = parts('dav-11111111111111', 3)[::2]
        result = self.audit()
        self.assertEqual(result.status, 'warn')
        self.assertIn(f'3 组 {self.n + self.m + 1} 片', result.detail)
        self.assertIn('1 组为非当前版本', result.detail)
        self.assertIn('2 组分片不齐', result.detail)

    def test_budget_warning_does_not_change_release_gate(self):
        # 4.75 MiB central + 249 parts = 191.5 MiB, then 192.25 MiB.
        self.programs = {space(i): parts('dav-11111111111111', 83) for i in (1, 2, 3)}
        self.assertEqual(self.audit().status, 'ok')
        self.programs[space(3)] = parts('dav-11111111111111', 84)
        notice = self.audit()
        self.assertEqual(notice.status, 'warn')
        self.assertIn('192 MiB 复核线', notice.detail)
        self.assertEqual(self.view.remaining, 187.25 * MIB)

    def test_incomplete_reads_and_ambiguous_inventory_never_publish_a_total(self):
        for invalid in ('bad 1 2h', self.programs[space(1)][0], 'dav-11111111111111-99 bad'):
            with self.subTest(invalid=invalid):
                self.programs[space(1)].append(invalid)
                self.assertEqual(self.audit().status, 'fail')
                self.programs[space(1)].pop()
        self.kube.table.side_effect = PermissionError('secret-value')
        result = self.audit()
        self.assertEqual(result.status, 'fail')
        self.assertNotIn('secret-value', result.detail)
        self.assertNotIn('MiB', result.detail)

    def test_inventory_refuses_namespace_replacement_or_ambiguous_scope(self):
        changed = [*self.spaces[:-1], [space(3), 'replacement']]
        self.kube.rows.side_effect = [
            self.spaces, changed, [*self.spaces, self.spaces[1]], [['coder-u-?', 'u']], [],
        ]
        for _ in range(4):
            self.assertEqual(self.audit().status, 'fail')

    def test_no_accounts_and_malformed_manifest_are_distinct(self):
        self.kube.rows.return_value = [['default', 'uid']]
        self.assertIn('0 个空间中 0 个有副本', self.audit().detail)
        self.kube.table.assert_not_called()
        spec = dav_cache.manifest()
        volume = next(v for v in spec['volumes'] if v['name'] == 'release-parts')
        volume['projected']['sources'][0]['configMap']['name'] = 'unrelated'
        with patch.object(dav_cache, 'manifest', return_value=spec):
            self.assertEqual(self.audit().status, 'fail')

    def test_ordinary_doctor_does_not_add_calls_for_each_student(self):
        with patch.object(network, 'inspect', return_value=self.view):
            central, = network.cache(self.kube)
        self.assertEqual(central.key, 'control.cache')
        self.kube.rows.assert_not_called()
        self.kube.table.assert_not_called()

    @patch.object(labctl, 'cluster')
    def test_cli_is_control_only(self, cluster):
        with patch.object(sys, 'argv', ['labctl.py', 'doctor', '--student-cache']):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                labctl.main()
        cluster.assert_not_called()
        with patch.object(sys, 'argv', ['labctl.py', 'control', '--student-cache']), patch.object(labctl, 'output'):
            labctl.main()
        cluster.assert_called_once_with(control_only=True, disk=False, sample=None, student_cache=True)


if __name__ == '__main__':
    unittest.main()

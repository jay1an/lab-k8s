"""Student delivery failures cannot be hidden by a more recent successful tick."""

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from lab_health import cluster, observe, students


class StudentHealth(unittest.TestCase):
    def test_all_outcomes_and_empty_roster(self):
        kube = Mock()
        counts = {key: 0 for key in ('total', *students.NORMAL, *students.ATTENTION, *students.ERRORS)}
        kube.student_delivery.return_value = counts
        row, = students.delivery(kube)
        self.assertEqual(row.status, 'ok')
        self.assertIn('暂无', row.detail)
        for keys, expected in (
            (students.NORMAL, 'ok'), (students.ATTENTION, 'warn'), (students.ERRORS, 'fail')
        ):
            for key, label in keys.items():
                with self.subTest(key=key), patch.dict(counts, {'total': 1, key: 1}):
                    row, = students.delivery(kube)
                    self.assertEqual((row.key, row.status), ('student_delivery', expected))
                    self.assertIn(label, row.detail)
        counts.update(total=6, ready=3, waiting=1, retry=1, inconsistent=1)
        row, = students.delivery(kube)
        self.assertEqual(row.status, 'fail')
        self.assertIn(students.ATTENTION['retry'], row.detail)
        self.assertIn(students.ERRORS['inconsistent'], row.detail)
        for bad in ({'total': 7}, {'retry': True}, {'private': 'unwanted'}, {'inconsistent': -1}):
            with patch.dict(counts, bad), self.assertRaises(ValueError):
                list(students.delivery(kube))

    def test_read_only_totals_never_include_identities(self):
        kube = cluster.Cluster.__new__(cluster.Cluster)
        kube.context = 'trial-context'
        with patch.object(cluster, 'command', return_value='{}') as cmd:
            self.assertEqual(kube.student_delivery(), {})
        args = cmd.call_args.args
        self.assertEqual(args[:-1], ('--context', kube.context, *cluster.policy_summary.READ))
        query = args[-1]
        self.assertTrue(query.startswith('BEGIN READ ONLY;') and query.endswith('ROLLBACK;'))
        self.assertIn('student_services', query)
        with patch.object(cluster, 'command', side_effect=RuntimeError('private contents')):
            result, = observe('student_delivery', 'test', lambda: students.delivery(kube), 'read failed')
        self.assertEqual(result.status, 'fail')
        self.assertNotIn('private', result.detail)

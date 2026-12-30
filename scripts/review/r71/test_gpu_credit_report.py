"""No account, Pod or database needed to test the anonymous operator summary."""

import json
from pathlib import Path
import sys
import unittest
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from gpu_credit_report import QA_OWNER, distribution, report, statement, verify_overview

MONTH = '2026-12'


class SimulationReport(unittest.TestCase):
    def setUp(self):
        self.other = str(uuid4())
        self.run = dict(id=str(uuid4()), source='training', state='closed', cards=2, queue_seconds=71)
        self.totals = dict(period=MONTH, simulated=True, monthly_credits=1, extra_credits=0, entry_count=2,
                           card_seconds=3600, used_point_seconds=3600, held_point_seconds=900,
                           review_count=1, waived_point_seconds=0)
        self.more = dict(self.totals, items=[dict(self.run, source='workspace', state='running')])

    def get(self, path):
        parsed = urlsplit(path)
        if parsed.path == '/admin/users':
            rows = [dict(subject=dict(coder_user_id=key)) for key in (self.other, QA_OWNER)]
            return dict(items=rows, next_cursor=None)
        if parsed.path == '/me/gpu-credits':
            return dict(current_period=MONTH)
        args = parse_qs(parsed.query)
        self.assertEqual(args['period'], [MONTH])
        if parsed.path == '/admin/users/' + QA_OWNER + '/gpu-credits':
            return dict(self.totals, entry_count=1, review_count=0, monthly_credits=0,
                        items=[dict(self.run, cards=1, queue_seconds=12)])
        self.assertEqual(parsed.path, '/admin/users/' + self.other + '/gpu-credits')
        if 'cursor' in args:
            self.assertEqual(args['cursor'], ['a+/='])
            return self.more
        return dict(self.totals, items=[self.run], next_cursor='a+/=')

    def test_no_identities_qa_blending_or_double_counting(self):
        data = report(self.get, None)
        for private in (self.other, self.run['id'], QA_OWNER):
            self.assertNotIn(private, json.dumps(data))
        regular = data['regular']
        self.assertEqual(regular['runs'], 2)
        self.assertEqual(regular['open_runs'], 1)
        self.assertEqual(regular['card_hours'], 1)
        self.assertEqual(regular['review_count'], 1)
        self.assertEqual(regular['accounts_over_allowance'], 0)
        self.assertEqual(regular['held_points'], 0.25)
        self.assertEqual(regular['single_queue_seconds'], dict(samples=0))
        self.assertEqual(regular['multi_queue_seconds'], dict(samples=1, median=71, p90=71))
        self.assertEqual(data['qa']['accounts_over_allowance'], 1)
        self.assertEqual(data['qa']['single_queue_seconds']['median'], 12)
        self.assertEqual(distribution(list(range(1, 11))), dict(samples=10, median=5.5, p90=9))

    def test_self_verification_never_requires_admin(self):
        def own(path):
            self.assertEqual(path, '/me/gpu-credits?period=' + MONTH)
            return dict(self.totals, entry_count=1, items=[self.run])
        _, rows = statement(own, None, MONTH)
        self.assertEqual(rows, [self.run])

    def test_compare_current_roster_and_settled_rows_without_identifiers(self):
        qa = dict(coder_user_id=QA_OWNER, username='tester', status='active', is_admin=False,
                  academic_role='student')
        other = dict(qa, coder_user_id=self.other, username='another', display_name='Learner')
        base = dict(self.totals, open_count=0, returned_point_seconds=0, training_card_seconds=3600,
                    training_count=1, held_point_seconds=0, review_count=0, available_point_seconds=0)
        account = dict(base, **qa, verification=True, display_name='')
        running = dict(base, **other, verification=False, open_count=1)
        data = dict(period=MONTH, current_period=MONTH, simulated=True, items=[account, running], pending_students=[])
        first = dict(self.run, card_seconds=3600, used_point_seconds=3600, held_point_seconds=0,
                     returned_point_seconds=0, waived_point_seconds=0, review=False)
        last = dict(first, source='workspace', card_seconds=0, used_point_seconds=0)

        def read(path):
            if path == '/admin/gpu-credits':
                return data
            if path.startswith('/admin/users?'):
                return dict(items=[dict(subject=qa), dict(subject=other)], next_cursor=None)
            if QA_OWNER in path:
                if 'cursor=' in path:
                    return dict(base, items=[last])
                return dict(base, items=[first], next_cursor='more')
            return self.get(path)

        self.assertEqual(verify_overview(read), dict(period=MONTH, simulated=True, accounts=2, checked_accounts=1,
                                                    deferred_accounts=1, checked_entries=2, pending_students=0))
        for change in (dict(verification=False), dict(academic_role='teacher'), dict(training_count=2),
                       dict(training_card_seconds=0), dict(used_point_seconds=3601), dict(review_count=1)):
            data['items'][0] = dict(account, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_overview(read)
        data['items'] = [account, account, running]
        with self.assertRaises(ValueError):
            verify_overview(read)
        data['items'] = [account, running]
        last['card_seconds'] = 1
        with self.assertRaises(ValueError):
            verify_overview(read)
        last['card_seconds'] = 0
        account['available_point_seconds'] = base['available_point_seconds'] = 9
        with self.assertRaises(ValueError):
            verify_overview(read)

    def test_discard_partial_or_ambiguous_results(self):
        good = self.more
        for change in (dict(next_cursor='a+/='), dict(entry_count=3), dict(period='2026-11'),
                       dict(items=[]), dict(items=[self.run]), dict(simulated=False)):
            self.more = dict(good, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                report(self.get, MONTH)

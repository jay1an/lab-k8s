"""Role selection never imports Coder trial or GPU workspace actions."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from verification_accounts import ACCOUNTS, CLOUD, PORTAL, QA_OWNER, select


class Accounts(unittest.TestCase):
    def setUp(self):
        self.qa = dict(username=ACCOUNTS['qa'], idp_user_id='independent', coder_user_id=QA_OWNER)
        directory = [
            (dict(username=ACCOUNTS[k], idp_user_id=k), set()) for k in ('a', 'b', 'teacher', 'admin')
        ]
        self.auth = SimpleNamespace(
            cloud=dict(nc=CLOUD, accounts=Mock(return_value=directory)),
            pilot=Mock(return_value=(self.qa, 'coder-u-' + QA_OWNER)),
        )

    def test_exact_profile_and_owner(self):
        self.assertIs(select('qa', self.auth), self.qa)
        self.auth.cloud['accounts'].assert_not_called()
        for key in ('a', 'b', 'teacher', 'admin'):
            self.assertEqual(select(key, self.auth)['idp_user_id'], key)
        self.auth.pilot.assert_called_once()
        self.assertNotIn('teacher', PORTAL)

    def test_wrong_origin_stops_before_any_identity_is_loaded(self):
        self.auth.cloud['nc'] = 'https://unknown.invalid'
        with self.assertRaises(RuntimeError):
            select('qa', self.auth)
        self.auth.cloud['accounts'].assert_not_called()
        self.auth.pilot.assert_not_called()

    def test_mixed_profiles_and_namespace_refused(self):
        for mutation in ({'coder_user_id': 'different'}, {'username': ACCOUNTS['b']}, {'idp_user_id': ''}):
            self.auth.pilot.return_value = dict(self.qa, **mutation), 'coder-u-' + QA_OWNER
            with self.assertRaises(RuntimeError):
                select('qa', self.auth)
        self.auth.pilot.return_value = self.qa, 'wrong'
        with self.assertRaises(RuntimeError):
            select('qa', self.auth)
        self.auth.cloud['accounts'].return_value = []
        with self.assertRaises(RuntimeError):
            select('teacher', self.auth)

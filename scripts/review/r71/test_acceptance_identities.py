"""Synthetic bindings only. Never load the operator's saved identities."""

import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

OPS = Path(__file__).resolve().parents[2] / 'operations'
sys.path.insert(0, str(OPS))
import acceptance_identities


def binding(name):
    return dict(username=name, coder_user_id=str(uuid4()), idp_user_id=str(uuid4()))


class PilotBindings(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = Path(folder.name) / 'target'
        self.students = [dict(binding(name), is_admin=False, password=name) for name in ('r22b', 'r22a')]
        self.teacher = dict(binding('r45-teacher'), password='teacher-fixture')
        self.admin = binding('r8-admin')
        self.auth = [dict(username='r8-admin', lab_admin=True, password='admin-fixture')]
        self.save()

    def save(self):
        for filename, record in (
            ('prepare-home-r22f/private/accounts.json', dict(accounts=self.students)),
            ('r45-teacher/private/teacher.json', self.teacher),
            ('r45-teacher/private/admin-binding.json', self.admin),
            ('prepare-a1-68d115ec/private/browser-accounts.json', dict(accounts=self.auth)),
        ):
            path = self.target / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(record))

    def test_read_after_operator_import_paths_are_restored(self):
        with patch.object(sys, 'path', list(sys.path)):
            script = runpy.run_path(str(OPS / 'nextcloud-library-verify.py'))
        accounts = script['accounts']
        with patch.dict(accounts.__globals__, root=self.target.parent), patch.dict(sys.modules, common=None):
            rows = list(accounts())
        self.assertEqual([a['username'] for a, _ in rows], ['r22b', 'r22a', 'r45-teacher', 'r8-admin'])
        self.assertEqual(rows[0][1], rows[1][1])
        self.assertNotEqual(rows[0][1], rows[2][1])
        self.assertEqual(rows[3][1], rows[2][1] | {'admin', 'lab-library-admins'})
        self.assertEqual(rows[3][0]['coder_user_id'], self.admin['coder_user_id'])

    def rejected(self):
        self.save()
        with self.assertRaisesRegex(RuntimeError, '身份绑定') as failure:
            acceptance_identities.read(self.target)
        self.assertNotIn('fixture', str(failure.exception))

    def test_credentials_cannot_redirect_an_administrator(self):
        self.auth[0]['username'] = 'other'
        self.rejected()
        self.auth[0]['username'] = 'r8-admin'
        self.auth.append(self.auth[0])
        self.rejected()

    def test_reject_reused_identities_and_roles_before_first_login(self):
        self.teacher['idp_user_id'] = self.students[1]['idp_user_id']
        self.rejected()
        self.teacher['idp_user_id'] = str(uuid4())
        self.students[0]['is_admin'] = True
        self.rejected()

    def test_binding_cannot_replace_credentials(self):
        self.admin['password'] = 'other-fixture'
        self.rejected()

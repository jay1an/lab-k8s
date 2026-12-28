"""Prove an independent operator can prepare a release without reading any live files."""

import hashlib
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import operator_site as site


class OperatorSiteTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name).resolve()
        self.user = SimpleNamespace(pw_name='maintainer-b', pw_uid=os.getuid(), pw_dir=str(self.home))
        self.project = self.home / 'sources/my-lab'
        self.secret = self.home / 'private'
        self.binary = self.home / 'tools/coder'
        for folder in (self.secret, self.project, self.binary.parent):
            folder.mkdir(mode=0o700, parents=True)
        for name in ('a1-inputs.json', 'coder-first-user.json'):
            (self.secret / name).touch(mode=0o600)
        self.binary.write_bytes(b'synthetic')
        self.binary.chmod(0o700)
        self.profile = site.Site(
            site.HOST, site.CONTEXT, self.user.pw_name, self.project, self.secret, self.binary
        )
        digest = patch.object(site, 'CODER_SHA', hashlib.sha256(b'synthetic').hexdigest())
        digest.start()
        self.addCleanup(digest.stop)

    def test_independent_checkout_and_frozen_release(self):
        site.enroll(self.user, self.profile)
        site.enroll(self.user, self.profile)
        release = self.project / site.QUEUE / 'releases' / ('c' * 40)
        for folder in (self.project, release):
            self.assertEqual(site.read(self.user, folder), self.profile)
        with self.assertRaisesRegex(RuntimeError, 'checkout'):
            site.read(self.user, self.home / 'other')
        with self.assertRaisesRegex(RuntimeError, 'package'):
            site.read(self.user, release.with_name('tmp'))
        self.user.pw_name = 'other'
        with self.assertRaisesRegex(RuntimeError, 'identity'):
            site.read(self.user)

    def test_old_release_directory_is_still_a_live_dependency(self):
        site.enroll(self.user, self.profile)
        moved = self.home / 'archive'
        self.binary.parent.rename(moved)
        self.binary.parent.symlink_to(moved, target_is_directory=True)
        self.assertEqual(self.binary.read_bytes(), b'synthetic')
        with self.assertRaisesRegex(RuntimeError, 'permissions'):
            site.read(self.user, self.project)
        self.binary.parent.unlink()
        moved.rename(self.binary.parent)
        site.read(self.user, self.project).check_binary()

    def test_secret_or_binary_drift(self):
        site.enroll(self.user, self.profile)
        self.binary.write_bytes(b'substitution')
        with self.assertRaisesRegex(RuntimeError, 'build'):
            site.read(self.user).check_binary()
        secret = self.secret / 'a1-inputs.json'
        secret.chmod(0o640)
        with self.assertRaisesRegex(RuntimeError, 'permissions'):
            site.read(self.user)
        secret.unlink()
        secret.symlink_to(self.secret / 'coder-first-user.json')
        with self.assertRaisesRegex(RuntimeError, 'permissions'):
            site.read(self.user)

    def test_profile_location_is_not_program_input(self):
        site.enroll(self.user, self.profile)
        path = self.home / site.PROFILE
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        for text in ('with spaces', '%n', '$(command)', 'x;echo'):
            path.write_text(self.profile.dump().replace('/my-lab', '/' + text))
            with self.assertRaisesRegex(RuntimeError, 'path'):
                site.read(self.user)
        path.unlink()
        path.symlink_to(self.binary)
        with self.assertRaisesRegex(RuntimeError, 'permissions'):
            site.read(self.user)

    def test_wrong_host_does_not_check_kube_context(self):
        with (
            patch.object(site, 'local_user', return_value=self.user),
            patch.object(site.socket, 'gethostname', return_value='other'),
            patch.object(site.subprocess, 'check_output') as call,
        ):
            with self.assertRaisesRegex(RuntimeError, 'host'):
                site.identity()
            call.assert_not_called()

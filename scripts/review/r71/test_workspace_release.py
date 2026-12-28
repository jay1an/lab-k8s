"""Offline templates and aggregate parity. Never uses a real account or kubeconfig."""

from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import workspace_release as release
import workspace_templates as builder
from lab_health.cluster import workspace_templates


class RuntimeSource(unittest.TestCase):
    def test_both_templates_with_no_git_or_operator_files(self):
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()), patch.object(subprocess, 'Popen') as launch:
            output = Path(folder) / 'result'
            builder.build(output)
            with self.assertRaisesRegex(RuntimeError, 'new output'):
                builder.build(output)
            for name in release.TEMPLATES:
                content = (output / (name + '.tar')).read_bytes()
                expected = builder.runtime_files(name)
                self.assertEqual(content, builder.archive(dict(reversed(list(expected.items())))))
                with tarfile.open(fileobj=BytesIO(content)) as src:
                    self.assertEqual(src.getnames(), sorted(expected))
                    self.assertEqual(len(src.getnames()), 8)
                    for file in src:
                        self.assertTrue(file.isfile())
                        self.assertEqual((file.uid, file.gid, file.mtime), (0, 0, 0))
                        self.assertEqual(src.extractfile(file).read(), expected[file.name])
                main = expected['main.tf']
                self.assertNotIn(b'{{', main)
                self.assertNotIn(b'{%', main)
                self.assertNotIn(b'contains(["', main.split(b'data "external" "lab_policy_admit"')[1][:180])
                self.assertIn(b'program', main)
                self.assertIn(b'/opt/lab/runtime/bin/lab-policy-helper-r50', main)
                self.assertIn(b'local.exchange_expected && local.exchange_ready', main)
                self.assertEqual(b'gpu_parameter_guard' in main, name == 'lab-gpu-t4')
            launch.assert_not_called()

    def test_unreviewed_edit_is_preview_only(self):
        name = 'lab-cpu-small'
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            target = Path(folder) / 'preview'
            original = builder.render(name)
            with patch.object(builder, 'render', return_value=original + b'# edit\n'):
                with self.assertRaisesRegex(RuntimeError, 'unreviewed'):
                    builder.build()
                builder.preview(target)
            self.assertEqual((target / name / 'main.tf').read_bytes(), original + b'# edit\n')
            self.assertFalse(list(target.glob('*.tar')))
            with self.assertRaises(FileExistsError):
                builder.preview(target)

    def test_historical_package_may_contain_notes_but_no_second_module(self):
        name = 'lab-gpu-t4'
        files = builder.runtime_files(name)
        for filename, valid in [('README.md', True), ('extra.tf.json', False), ('other.auto.tfvars', False),
                                ('terraform.tfvars.json', False), ('main.tf', False)]:
            original = builder.archive({**files, filename: b'unreviewed'})
            with self.subTest(filename=filename), patch.dict(builder.R79_ARCHIVES, {name: builder.digest(original)}):
                if valid:
                    builder.verify_original(name, original)
                else:
                    with self.assertRaises(RuntimeError):
                        builder.verify_original(name, original)


class LiveComparison(unittest.TestCase):
    def setUp(self):
        self.grants = {str(uuid4()): ['models', 'datasets']}
        self.rows = []
        for name, settings in release.settings().items():
            self.rows.append(dict(
                name=name, id=release.TEMPLATES[name], digest=release.R79_ARCHIVES[name],
                settings={k: v if type(v) is str else json.dumps(v) for k, v in settings.items()},
                unexpected=False, grants=release.grant_digest(self.grants),
            ))

    def test_static_read_only_requests_and_no_identity_in_result(self):
        def table(*args):
            if args == release.CLAIMS:
                return json.dumps(self.grants)
            self.assertEqual(args[:-1], release.READ)
            self.assertTrue(args[-1].strip().startswith('BEGIN READ ONLY;'))
            self.assertTrue(args[-1].strip().endswith('ROLLBACK;'))
            self.assertNotIn(next(iter(self.grants)), args[-1])
            return json.dumps(self.rows)

        cluster = type('Reader', (), {'table': staticmethod(table)})()
        result, = workspace_templates(cluster)
        self.assertEqual(result.status, 'ok')
        self.assertNotIn(next(iter(self.grants)), result.detail)

    def test_wrong_version_archive_unreviewed_defaults_and_renamed_template(self):
        for change in [dict(id='other'), dict(digest='changed'), dict(unexpected=True), dict(name='unknown')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                release.compare([self.rows[0], self.rows[1] | change], self.grants)
        with self.assertRaises(ValueError):
            release.compare([self.rows[0], self.rows[0]], self.grants)

    def test_flag_types_matter_and_no_actual_values_leak(self):
        self.rows[0]['settings']['enable_exchange'] = '1'
        with self.assertRaisesRegex(ValueError, 'enable_exchange'):
            release.compare(self.rows, self.grants)
        self.rows[0]['settings']['enable_exchange'] = 'true'
        self.rows[0]['settings']['coder_access_host'] = 'private.invalid'
        with self.assertRaises(ValueError) as error:
            release.compare(self.rows, self.grants)
        self.assertNotIn('private.invalid', str(error.exception))

    def test_grants_ignore_order_but_require_both_agreement_and_valid_claims(self):
        owner, = self.grants
        release.compare(self.rows, {owner: ['datasets', 'models']})
        for claims in ({}, {owner: ['datasets']}, {owner: ['other']}, {owner: ['models', 'models']},
                       {owner: []}, {owner: [None]}, {owner: [[]]}):
            with self.assertRaises(ValueError) as error:
                release.compare(self.rows, claims)
            self.assertNotIn(owner, str(error.exception))

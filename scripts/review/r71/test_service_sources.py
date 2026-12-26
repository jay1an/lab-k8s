"""Offline service releases must take sibling modules from the same Git revision."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from r58 import build


def sibling(name):
    return {'Old': {'Path': 'lab.internal/' + name}, 'New': {'Path': '../' + name}}


class ServiceSources(unittest.TestCase):
    def test_go_mod_comes_from_the_pinned_revision(self):
        rev = '3' * 40
        for manifest, folders in (
            ({'Replace': None}, []),
            ({'Replace': [sibling('training-hardware')]}, ['services/training-hardware']),
            ({'Replace': [sibling('training-hardware'), sibling('resource-accounting')]},
             ['services/resource-accounting', 'services/training-hardware']),
        ):
            payload = b'module lab.internal/test\n'
            with patch.object(build.subprocess, 'check_output', side_effect=[payload, json.dumps(manifest)]) as run:
                self.assertEqual(build.service_sources('lab-runtime', rev), ['services/lab-runtime', *folders])
                fetch, parse = run.call_args_list
                self.assertEqual(fetch.args[0], ['git', 'show', f'{rev}:services/lab-runtime/go.mod'])
                self.assertEqual(parse.kwargs['input'], payload)
                self.assertEqual(parse.kwargs['env']['GOPROXY'], 'off')
                self.assertEqual(parse.kwargs['env']['GOWORK'], 'off')

    def test_no_unrelated_directory_or_worktree_fallback(self):
        for path in ('/tmp/other', '../../../other', '..', './local', '../training-hardware', '../a/b'):
            spec = sibling('resource-accounting')
            spec['New']['Path'] = path
            with self.assertRaises(ValueError):
                build.sibling_modules({'Replace': [spec]})
        with patch.object(build.subprocess, 'check_output', side_effect=AssertionError):
            for service, revision in (('foo', '3' * 40), ('lab-runtime', 'HEAD')):
                with self.assertRaises(ValueError):
                    build.service_sources(service, revision)

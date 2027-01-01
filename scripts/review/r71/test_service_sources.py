"""Offline service releases must take sibling modules from the same Git revision."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import service_builds
import dav_artifact
from releases import build
import release_files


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


class RebuildPlan(unittest.TestCase):
    def test_each_service_includes_its_previous_distinct_binary(self):
        v = service_builds.versions
        hardware = service_builds.hardware
        expected = {hardware.READER, hardware.PREVIOUS_READER, hardware.SENSOR}
        for name in ('lab-policy', 'lab-runtime'):
            history = [pin.digest for _, app, pin in v.MAINTENANCE_RELEASES if app == name]
            expected.update(history[-2:])
        with (
            patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)),
            patch.object(build, 'compile_program') as compile_program,
            patch.object(build, 'build', side_effect=AssertionError('updated release directory')),
            patch('builtins.print'),
        ):
            service_builds.verify({'HOME': '/unused'})
        calls = compile_program.call_args_list
        self.assertEqual({c.kwargs['expected'] for c in calls}, expected)
        self.assertEqual(len(calls), len(expected))
        self.assertEqual([c.args for c in calls if c.kwargs['collector']],
                         [('lab-resources', hardware.SENSOR_SOURCE)])

    def test_no_rollback_in_supplied_history_is_not_a_pass(self):
        v = service_builds.versions
        with patch.object(v, 'MAINTENANCE_PATHS', ()), self.assertRaisesRegex(ValueError, 'lab-policy'):
            list(service_builds.programs())

    def test_missing_history_stops_before_building(self):
        with (
            patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)),
            patch.object(build, 'compile_program', side_effect=AssertionError('unexpected compilation')),
            self.assertRaisesRegex(RuntimeError, '克隆深度'),
        ):
            service_builds.verify({'HOME': '/unused'})


class ServiceArtifacts(unittest.TestCase):
    app, revision = 'lab-policy', 'c' * 40
    data = b'compiled service'
    digest = hashlib.sha256(data).hexdigest()

    def setUp(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.directory = work / 'target'
        self.directory.mkdir(mode=0o700)
        self.enterContext(patch.object(build, 'target', self.directory))
        self.output = self.directory / ('lab-policy-' + self.revision[:12])

    def test_cached_program_must_match_and_must_not_be_a_link(self):
        with patch.object(build, 'compile_program', side_effect=AssertionError('rebuilt existing program')):
            self.output.write_bytes(self.data)
            self.assertEqual(build.program(self.app, self.revision, self.digest), self.data)
            with self.assertRaisesRegex(RuntimeError, 'digest'):
                build.program(self.app, self.revision, 'a' * 64)
            original = self.output.rename(self.directory / 'unrelated')
            self.output.symlink_to(original)
            with self.assertRaisesRegex(RuntimeError, 'regular'):
                build.program(self.app, self.revision, self.digest)
            self.assertEqual(original.read_bytes(), self.data)
            self.assertTrue(self.output.is_symlink())

    def test_incomplete_or_mismatched_build_is_never_installed(self):
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode='w'):
            pass

        def compile_stub(args, **kwargs):
            Path(args[args.index('-o') + 1]).write_bytes(self.data)
            if interrupted:
                raise subprocess.CalledProcessError(1, args)

        with (
            patch.object(build, 'service_sources', return_value=['services/lab-policy']),
            patch.object(build.subprocess, 'check_output', return_value=archive.getvalue()),
            patch.object(build.subprocess, 'run', side_effect=compile_stub),
        ):
            interrupted = True
            with self.assertRaises(subprocess.CalledProcessError):
                build.program(self.app, self.revision, self.digest)
            self.assertFalse(any(self.directory.iterdir()))
            interrupted = False
            with self.assertRaisesRegex(RuntimeError, 'digest'):
                build.program(self.app, self.revision, 'a' * 64)
            self.assertFalse(any(self.directory.iterdir()))
            with patch('builtins.print'):
                self.assertEqual(build.program(self.app, self.revision, self.digest), self.data)
            self.assertEqual(list(self.directory.iterdir()), [self.output])
            self.assertEqual(self.output.stat().st_mode & 0o777, 0o700)

    def test_concurrent_writers_never_replace_an_existing_file(self):
        link = os.link
        for second in (self.data, b'different result'):
            with self.subTest(matches=self.data == second):
                def concurrent(source, output):
                    output.write_bytes(self.data)
                    self.first = output.stat().st_ino
                    return link(source, output)

                with patch.object(os, 'link', side_effect=concurrent):
                    if self.data == second:
                        release_files.preserve(self.output, second)
                    else:
                        with self.assertRaisesRegex(RuntimeError, 'already exists'):
                            release_files.preserve(self.output, second)
                self.assertEqual(self.output.stat().st_ino, self.first)
                self.assertEqual(self.output.read_bytes(), self.data)
                self.output.unlink()
                self.assertFalse(any(self.directory.iterdir()))

    def test_bad_cache_path_and_failed_fsync_leave_no_program(self):
        self.directory.rmdir()
        with tempfile.TemporaryDirectory() as other:
            self.directory.symlink_to(other, target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError, 'directory'):
                build.program(self.app, self.revision, self.digest)
            self.assertFalse(any(Path(other).iterdir()))
        self.directory.unlink()
        self.directory.mkdir()
        with patch.object(os, 'fsync', side_effect=OSError('interrupted')), self.assertRaises(OSError):
            release_files.preserve(self.output, self.data)
        self.assertFalse(any(self.directory.iterdir()))

    def test_dav_programs_follow_the_same_build_environment(self):
        package = io.BytesIO()
        with tarfile.open(fileobj=package, mode='w'):
            pass

        def compile_stub(args, **kwargs):
            self.assertEqual(kwargs['env'], build.go_environment())
            self.assertIn('-trimpath', args)
            self.assertIn('-buildvcs=false', args)
            self.assertEqual(args[-1], './cmd/exchange-dav')
            Path(args[args.index('-o') + 1]).write_bytes(self.data)

        with (
            patch.dict(os.environ, {'GOAMD64': 'v3', 'GOFLAGS': '-tags=other', 'GOEXPERIMENT': 'custom',
                                    'KUBECONFIG': '/operator'}, clear=True),
            patch.object(dav_artifact.shutil, 'which', return_value='/mock/go'),
            patch.object(subprocess, 'check_output', return_value=package.getvalue()),
            patch.object(subprocess, 'run', side_effect=compile_stub),
        ):
            self.assertEqual(dav_artifact.build(self.revision, self.directory), self.data)

    def test_only_cache_settings_and_fixed_platform_reach_the_go_tool(self):
        env = build.go_environment({
            'GOCACHE': '/compiler', 'GOMODCACHE': '/offline', 'GOENV': '/custom',
            'GOARCH': 'arm64', 'GOFLAGS': '-tags=staff', 'GOAMD64': 'v3',
            'GOEXPERIMENT': 'custom', 'KUBECONFIG': '/operator',
        })
        self.assertEqual(env['GOCACHE'], '/compiler')
        self.assertEqual(env['GOMODCACHE'], '/offline')
        self.assertEqual((env['GOARCH'], env['GOOS'], env['GOAMD64']), ('amd64', 'linux', 'v1'))
        self.assertEqual(env['GOENV'], 'off')
        self.assertFalse({'GOFLAGS', 'GOEXPERIMENT', 'KUBECONFIG'} & env.keys())

"""An interrupted build must not publish a partial tree or reuse a previous one."""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import portal_build as build


class PortalBuild(unittest.TestCase):
    def test_disposable_checkout_is_separate_from_the_published_tree(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            scratch = root / 'scratch'
            scratch.mkdir()
            source = root / build.APP
            (source / 'node_modules').mkdir(parents=True)
            (source / 'package-lock.json').write_text('{}')
            revision = '0' * 40
            dist = root / 'release/dist'

            def git(command, *args):
                if command == 'rev-parse':
                    return revision
                if command == 'show':
                    return '1'
                self.assertEqual(command, 'worktree')
                if args[0] == 'add':
                    temp = Path(args[-2])
                    self.assertTrue(temp.is_relative_to(scratch))
                    shutil.copytree(source, temp / build.APP, ignore=shutil.ignore_patterns('node_modules'))
                else:
                    self.assertEqual(args[0], 'remove')
                    shutil.rmtree(args[1])

            def compile_assets(args, *, cwd, **_):
                self.assertTrue(cwd.is_relative_to(scratch))
                self.assertFalse(dist.exists())
                self.assertTrue((cwd / 'node_modules').is_dir())
                (cwd / 'dist').mkdir()
                (cwd / 'dist/index.html').write_text('complete')

            def temporary(prefix):
                return tempfile.TemporaryDirectory(prefix=prefix, dir=scratch)

            with (patch.object(build, 'ROOT', root), patch.object(build, 'git', git),
                  patch.object(build, 'temporary', temporary), patch.object(build, 'signature', return_value='ok'),
                  patch.object(build.subprocess, 'run', compile_assets)):
                with self.assertRaisesRegex(ValueError, 'manifest'):
                    build.build(revision, dist, expected='different')
                self.assertEqual(list(dist.parent.iterdir()), [])
                self.assertEqual(list(scratch.iterdir()), [])
                build.build(revision, dist, expected='ok')
                self.assertEqual((dist / 'index.html').read_text(), 'complete')
                self.assertEqual(list(scratch.iterdir()), [])
                with self.assertRaises(FileExistsError):
                    build.build(revision, dist)

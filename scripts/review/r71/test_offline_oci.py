"""Exercise the lifecycle of a disposable offline build without using Buildah."""

from pathlib import Path
import hashlib
import io
import json
import os
import tarfile
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local import offline_oci as oci, oci_output


class OfflineBuild(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(oci, 'TARGET', self.root / 'target'))
        self.enterContext(patch.object(oci.os, 'geteuid', return_value=1000))
        self.host = self.enterContext(patch.object(oci_output.socket, 'gethostname', return_value='workstation'))
        self.other = self.root / 'keep'
        self.other.touch()

    def test_store_is_private_and_failure_preserves_neighbors(self):
        with self.assertRaisesRegex(RuntimeError, 'compilation'):
            with oci.workspace(self.root) as (work, builder):
                self.assertEqual(work.parent, self.root)
                self.assertEqual(work.stat().st_mode & 0o777, 0o700)
                self.assertIn(work / 'store', builder)
                self.assertIn(work / 'run', builder)
                (work / 'reference').symlink_to(self.other)
                raise RuntimeError('compilation')
        self.assertFalse(work.exists())
        self.assertTrue(self.other.exists())

    def test_unshare_is_scoped_to_this_job_on_success_and_failure(self):
        def fake_cleanup(cmd, check):
            self.assertTrue(check)
            self.assertEqual(cmd, builder + ['unshare', 'rm', '--one-file-system', '-rf', '--', work])
            shutil.rmtree(work)

        for success in (True, False):
            with (self.subTest(success=success),
                  patch.object(oci.subprocess, 'run', side_effect=fake_cleanup) as run):
                try:
                    with oci.workspace(self.root) as (work, builder):
                        (work / 'store').mkdir()
                        if not success:
                            raise InterruptedError()
                except InterruptedError:
                    self.assertFalse(success)
                run.assert_called_once()
                self.assertFalse(work.exists())
                self.assertTrue(self.other.exists())

    def test_changed_work_directory_is_not_removed(self):
        with (patch.object(oci.subprocess, 'run') as run,
              self.assertRaisesRegex(RuntimeError, 'refusing cleanup')):
            with oci.workspace(self.root) as (work, _):
                work.rename(self.root / 'moved')
                work.mkdir(mode=0o700)
                (work / 'store').mkdir()
        run.assert_not_called()
        self.assertTrue(work.exists())

    def test_control_host_cannot_fall_back_to_system_disk(self):
        self.assertEqual(oci_output.export_parent(oci.TARGET), oci.TARGET)
        self.host.return_value = 'lab-control-01'
        with (patch('archive_disk.check_volume', side_effect=RuntimeError('no volume')),
              self.assertRaisesRegex(RuntimeError, 'no volume')):
            oci_output.export_parent(oci.TARGET)
        with (patch('archive_disk.check_volume'),
              patch.object(oci.scratch, 'data_disk_available', return_value=False),
              self.assertRaisesRegex(RuntimeError, 'low on space')):
            oci_output.export_parent(oci.TARGET)

    def dav_fixture(self):
        out = self.root / 'dav'
        blob_dir = out / 'oci/blobs/sha256'
        blob_dir.mkdir(parents=True)
        executable = out / 'context/bin/exchange-dav'
        executable.parent.mkdir(parents=True)
        executable.write_bytes(b'fixture')

        def store(value):
            encoded = value if isinstance(value, bytes) else json.dumps(value).encode()
            digest = hashlib.sha256(encoded).hexdigest()
            (blob_dir / digest).write_bytes(encoded)
            return {'size': len(encoded), 'digest': 'sha256:' + digest}

        config = store({'os': 'linux', 'architecture': 'amd64',
                        'config': {'Entrypoint': ['/exchange-dav'], 'User': '65532:65532'}})
        layer = io.BytesIO()
        with tarfile.open(fileobj=layer, mode='w') as archive:
            archive.add(executable, 'exchange-dav')
        manifest = store({'config': config, 'layers': [store(layer.getvalue())]})
        (out / 'oci/index.json').write_text(json.dumps({'manifests': [manifest]}))
        (out / 'digest').write_text(manifest['digest'])
        return out, executable, blob_dir / config['digest'].split(':')[1]

    def test_valid_export_is_verified_against_the_compiled_executable(self):
        out, executable, _ = self.dav_fixture()
        with patch('builtins.print'):
            oci.verify_export(out, 'exchange-dav')
        executable.write_bytes(b'changed')
        with self.assertRaisesRegex(RuntimeError, 'executable changed'):
            oci.verify_export(out, 'exchange-dav')

    def test_modified_export_stops_before_publish(self):
        out, _, cfg = self.dav_fixture()
        cfg.write_bytes(b'-' * cfg.stat().st_size)
        with self.assertRaisesRegex(RuntimeError, 'OCI blob'):
            oci.verify_export(out, 'exchange-dav')

    def test_build_is_offline_and_uses_private_cache_on_control_host(self):
        with (patch.dict(os.environ, {'LAB_EXCHANGE_SYNC_ENABLED': 'true', 'GOCACHE': '/default'}),
              patch.object(oci.scratch, 'private_go_cache', return_value=self.root / 'gocache')):
            env = oci.build_environment(self.root / 'scratch')
            self.assertEqual(env['GOPROXY'], 'off')
            self.assertEqual(env['LAB_EXCHANGE_SYNC_ENABLED'], 'false')
            self.assertEqual(env['GOCACHE'], str(self.root / 'gocache'))
            self.assertEqual(env['TMPDIR'], env['GOTMPDIR'])
            self.assertEqual(env['TMPDIR'], str(self.root / 'scratch'))


if __name__ == '__main__':
    unittest.main()

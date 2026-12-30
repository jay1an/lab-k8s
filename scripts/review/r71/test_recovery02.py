"""Recovery lab contracts. Synthetic data only, no control host or real storage expected."""
from contextlib import redirect_stdout
import copy
import gzip
import io
import json
import runpy
import secrets
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

from cryptography import x509

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from recovery02 import cloud, edge, exercise, kube, runtime, sites, snapshot, visitor


class ExerciseBoundary(unittest.TestCase):
    def setUp(self):
        self.pod = runtime.sites()
        cloud.extend(self.pod)

    def test_offline_image_inventory_covers_the_exercise_without_a_cluster(self):
        script = kube.OPS / 'recover_02.py'
        output = io.StringIO()
        with (patch.object(sys, 'argv', [str(script), 'images']), redirect_stdout(output),
              patch.object(kube, 'context', side_effect=AssertionError),
              patch('os.umask'), patch('resource.setrlimit'), patch('signal.signal'),
              patch.object(sys, 'path', sys.path.copy()), patch('subprocess.Popen', side_effect=AssertionError)):
            runpy.run_path(str(script), run_name='__main__')
        result = json.loads(output.getvalue())
        by_name = {c['name']: c['image'] for c in self.pod['containers']}
        self.assertEqual(set(result), {'platform', 'cloud'})
        self.assertEqual(result['platform']['policy'], runtime.BASES['lab-policy'])
        self.assertEqual(set(result['cloud']), {'app', 'db', 'redis', 'web'})
        available = dict(result['platform'])
        for role, item in result['cloud'].items():
            self.assertEqual(set(item), {'reference', 'manifest', 'config'})
            self.assertEqual(item['config'], runtime.CLOUD_IDS[role])
            self.assertRegex(item['manifest'], r'^sha256:[0-9a-f]{64}$')
            self.assertTrue(item['reference'].endswith(':' + item['manifest'][7:31]))
            available[role] = item['reference']
        self.assertEqual(by_name.pop('gateway'), by_name['portal'])
        self.assertEqual(by_name.pop('browser'), by_name['app'])
        self.assertEqual(available, by_name)

    def test_cached_ids_must_match_even_for_imported_or_tagged_images(self):
        ex = exercise.Exercise('test', self.pod)
        ex.uid = 'expected'
        statuses = []
        for c in self.pod['containers']:
            role = 'app' if c['name'] == 'browser' else c['name']
            digest = runtime.CLOUD_IDS.get(role, 'import@' + c['image'].partition('@')[2])
            statuses.append({'name': c['name'], 'imageID': digest})
        pod = {'metadata': {'uid': ex.uid}, 'status': {'containerStatuses': statuses}}
        with patch.object(kube, 'get', return_value=pod), redirect_stdout(io.StringIO()):
            runtime.verify_images(ex)
            for item in statuses:
                with self.subTest(container=item['name']), patch.dict(item, imageID='sha256:' + '0' * 64):
                    with self.assertRaises(kube.GuardError):
                        runtime.verify_images(ex)
            statuses.pop()
            with self.assertRaises(kube.GuardError):
                runtime.verify_images(ex)

    def test_isolated_pod_has_only_bounded_ram(self):
        exercise.validate(self.pod, self.pod)
        self.assertFalse(self.pod['automountServiceAccountToken'])
        self.assertEqual(self.pod['dnsConfig']['nameservers'], ['127.0.0.1'])
        self.assertEqual(self.pod['hostAliases'], [{'ip': '127.0.0.1', 'hostnames': list(runtime.HOSTS)}])
        self.assertNotIn('secretKeyRef', json.dumps(self.pod))
        self.assertNotIn('192.168.', json.dumps(self.pod))
        self.assertTrue(all(c['imagePullPolicy'] == 'Never' for c in self.pod['containers']))
        self.assertIn('--provisioner-daemons=0', json.dumps(self.pod))

    def test_no_admission_injected_sidecar_credentials_or_storage(self):
        for field, value in [
                ('automountServiceAccountToken', True), ('enableServiceLinks', True),
                ('dnsPolicy', 'Default'), ('hostAliases', []), ('hostNetwork', True),
                ('hostIPC', True), ('activeDeadlineSeconds', 36000),
                ('initContainers', [{'name': 'new'}]), ('volumes', [{'hostPath': {'path': '/'}}]),
                ('containers', [*self.pod['containers'], {'name': 'unplanned'}])]:
            with self.subTest(field=field), self.assertRaises(kube.GuardError):
                exercise.validate(self.pod, {**self.pod, field: value})

    def test_reject_a_different_command_or_image(self):
        for change in [{'image': 'different'}, {'command': ['true']}, {'envFrom': [{'secretRef': {}}]}]:
            pod = copy.deepcopy(self.pod)
            pod['containers'][1].update(change)
            with self.assertRaises(kube.GuardError):
                exercise.validate(self.pod, pod)

    def test_create_namespace_error_cleans_only_our_uid(self):
        name = 'lab-recovery-' + '1' * 12
        labels = {kube.OWNER: name, 'pod-security.kubernetes.io/enforce': 'restricted'}
        reply = json.dumps({'metadata': {'uid': 'our-uid', 'labels': labels}})
        with (patch.object(kube.secrets, 'token_hex', return_value='1' * 12),
              patch.object(kube, 'run', return_value=reply), patch.object(kube, 'quarantine'),
              patch.object(kube, 'remove_namespace') as cleanup, redirect_stdout(io.StringIO())):
            with self.assertRaisesRegex(RuntimeError, 'during restore'):
                with kube.isolated_namespace():
                    raise RuntimeError('during restore')
            cleanup.assert_called_once_with(name, 'our-uid')

    def test_cleanup_blocked_for_unrelated_names_and_recreated_namespaces(self):
        with (patch.object(kube, 'run') as delete, patch.object(kube, 'get',
              return_value={'metadata': {'uid': 'different'}})):
            for name in ('lab-cloud', 'lab-recovery-', 'lab-recovery-' + 'a' * 12):
                with self.assertRaises(kube.GuardError):
                    kube.remove_namespace(name, 'expected')
            delete.assert_not_called()

    def test_startup_environment_is_never_passed_as_arguments(self):
        ex = Mock()
        runtime.launch(ex, 'app', SAMPLE="can't echo this")
        self.assertNotIn('echo this', repr(ex.execute.call_args.args))
        self.assertIn(b'echo this', ex.execute.call_args.kwargs['data'])
        with self.assertRaises(kube.GuardError):
            runtime.launch(ex, 'app', **{'bad;key': 'value'})

    def test_reject_unexpected_restored_role_before_any_change(self):
        db = Mock()
        db.sql.return_value = b'other'
        with self.assertRaises(kube.GuardError):
            sites.local_logins(db)
        self.assertEqual(db.sql.call_count, 1)
        self.assertTrue(db.sql.call_args.args[1].startswith('SELECT '))


class LocalBrowser(unittest.TestCase):
    def test_fresh_leaf_only_serves_known_names(self):
        ca, leaf, _ = edge.issue()
        cert = x509.load_pem_x509_certificate(leaf)
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        self.assertEqual(set(names.get_values_for_type(x509.DNSName)), set(runtime.HOSTS))
        self.assertNotEqual(ca, edge.issue()[0])
        self.assertIn('bind 127.0.0.1', edge.CADDYFILE)
        self.assertIn('CURLOPT_FOLLOWLOCATION => false', visitor.DRIVER)
        self.assertIn('CURLOPT_SSL_VERIFYPEER => true', visitor.DRIVER)

    def test_bad_redirects_and_credential_destinations_fail_before_any_request(self):
        ex = Mock()
        browser = visitor.Browser(ex)
        for target in ('http://' + runtime.IDP + '/', 'https://other.invalid/', 'https://127.0.0.1/',
                       'https://name@' + runtime.IDP + '/', visitor.CLOUD + '/path\r\nunk',
                       visitor.PORTAL + '/#parts', runtime.ISSUER + '\\escape'):
            with self.assertRaises((kube.GuardError, ValueError)):
                browser.visit(target)
        for target in (visitor.PORTAL + '/lab/', visitor.CLOUD + '/', runtime.ISSUER + '/different'):
            with self.assertRaises(kube.GuardError):
                browser.visit(target, form={'username': 'test'})
        ex.execute.assert_not_called()
        visitor.destination(runtime.ISSUER + '/login-actions/authenticate?key=sample', post=True)

    def test_only_non_overwriting_synthetic_file_allowed(self):
        ex = Mock()
        browser = visitor.Browser(ex)
        root = visitor.CLOUD + '/remote.php/dav/files/' + 'a' * 64 + '/'
        proof = 'a' * 64
        name = root + 'recovery-' + 'b' * 32 + '.txt'
        for path, headers in ((name, []), (root + 'data', ['If-None-Match: *'])):
            with self.assertRaises(kube.GuardError):
                browser.visit(path, proof=proof, headers=headers)
        ex.execute.assert_not_called()

    def test_local_portal_uses_exact_files(self):
        with tarfile.open(fileobj=io.BytesIO(runtime.portal_archive({'index.html': 'hello', 'assets/item-ba17a358.js': 'hello'}))) as archive:
            self.assertEqual(archive.extractfile('html/index.html').read(), b'hello')
            self.assertEqual(json.load(archive.extractfile('html/identity-config.json')), runtime.IDENTITY)
            self.assertEqual(gzip.decompress(archive.extractfile('html/assets/item-ba17a358.js.gz').read()), b'hello')
        self.assertIn(b'listen 127.0.0.1:8082;', edge.nginx())
        with self.assertRaises(kube.GuardError):
            runtime.portal_archive({'../site': 'no'})


class RecoveryMedia(unittest.TestCase):
    def test_daily_recovery_uses_escrow_with_no_live_export(self):
        """Exercise the normal key package, daily archive format, readback and safe extraction."""
        def archive(files):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode='w:gz') as tar:
                for name, data in files.items():
                    item = tarfile.TarInfo(name)
                    item.size = len(data)
                    tar.addfile(item, io.BytesIO(data))
            buf.seek(0)
            return buf

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            dest = root / 'daily'
            stamp = snapshot.datetime.now(snapshot.B['TZ']).strftime(snapshot.B['STAMP'])
            folder = dest / stamp
            folder.mkdir(parents=True)
            escrow = runpy.run_path(str(kube.OPS / 'platform-backup/recovery.py'))
            password, keys = secrets.token_hex(24), secrets.token_bytes(64)
            (root / 'key').write_bytes(keys[:32])
            package = 'lab-keyset-' + snapshot.sha256(keys).hexdigest()[:16] + '.enc'
            (root / package).write_bytes(escrow['seal'](password, keys))
            key = snapshot.CLOUD['derive'](keys[32:], 'live-' + stamp)
            inputs = {
                'app': {'./config/zzzzzz-lab-runtime.config.php': snapshot.RELEASE['config'].encode()},
                'files': {f'{path}/record': b'sample' for path in snapshot.ROOTS},
            }
            meta = {'stamp': stamp, 'frozen': False, 'counts': [1] * 5}
            for label, files in inputs.items():
                meta[label] = snapshot.CLOUD['save'](folder, key, label, archive(files))
            for name, data in [('manifest.aes', json.dumps(meta).encode()), ('db.aes', b'PGDMP-example')]:
                (folder / name).write_bytes(snapshot.B['encrypt'](key, name, data))
            before = {p.name: p.read_bytes() for p in folder.iterdir()}
            with (patch.dict(snapshot.B, BASE=root, PG_HOME=root), patch.dict(snapshot.DAILY, dest=dest),
                  patch.object(snapshot, 'space') as space, patch.object(snapshot, 'capture') as capture,
                  patch.object(snapshot.sys, 'stdin', Mock(isatty=lambda: True)),
                  patch.object(snapshot.getpass, 'getpass', return_value=password),
                  redirect_stdout(io.StringIO())):
                with snapshot.daily_copy() as result:
                    self.assertEqual(result.dump, b'PGDMP-example')
                    self.assertEqual((result.files / 'nextcloud-data/record').read_bytes(), b'sample')
                self.assertFalse(result.app.exists())
                space.assert_called_once_with(live=False)
                capture.assert_not_called()
            self.assertEqual(before, {p.name: p.read_bytes() for p in folder.iterdir()})

    def test_daily_missing_terminal_never_falls_back_to_production(self):
        with (patch.object(snapshot, 'space'), patch.object(snapshot, 'inventory', return_value=Path('day')),
              patch.object(snapshot, 'capture') as capture,
              patch.object(snapshot.sys, 'stdin', Mock(isatty=lambda: False)),
              patch.object(snapshot.getpass, 'getpass') as prompt, self.assertRaises(kube.GuardError)):
            with snapshot.daily_copy():
                self.fail('should not return a live copy')
        capture.assert_not_called()
        prompt.assert_not_called()

    def test_wrong_stamp_and_large_copy_fail_before_extraction(self):
        for meta in ({'stamp': 'other'}, {'stamp': 'day', 'frozen': False, 'app': [10**12]}):
            with (patch.dict(snapshot.B, decrypt=Mock(side_effect=[json.dumps(meta), b'PGDMP'])),
                  self.assertRaises(kube.GuardError)):
                snapshot.recover(Path('source'), Path('tmp'), 'day', b'key')

    def test_temporary_media_is_removed_on_failure_daily_unchanged(self):
        with tempfile.TemporaryDirectory() as base:
            paths = []

            def private(dir, **kwargs):
                paths.append(str(dir))
                return real_temporary(dir=base, **kwargs)

            real_temporary = tempfile.TemporaryDirectory
            with (patch.object(snapshot, 'space'), patch.object(snapshot, 'inventory'),
                  patch.object(snapshot, 'capture', side_effect=ValueError('simulated failure')),
                  patch.object(snapshot.tempfile, 'TemporaryDirectory', side_effect=private),
                  redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, 'simulated')):
                with snapshot.temporary_copy():
                    self.fail('cannot yield after an incomplete capture')
            self.assertEqual(paths, ['/dev/shm', str(snapshot.B['BASE'])])
            self.assertEqual(list(Path(base).iterdir()), [])


if __name__ == '__main__':
    unittest.main()

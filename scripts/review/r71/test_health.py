"""Read-only diagnostics must distinguish expected dormancy from real failure."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import labctl
from lab_health import Result, age_seconds, cluster, edge, local, observe, storage


class Health(unittest.TestCase):
    def test_downstream_reader_closing_preserves_check_status(self):
        # A pre-closed pipe is deterministic, unlike racing head against a small report.
        for flags in ('-IB', '-IBu'):
            for badge, code in (('ok', 0), ('warn', 1), ('fail', 2)):
                source = """
import sys
sys.path.insert(0, sys.argv[1])
from lab_health import Result
from lab_health.report import output
raise SystemExit(output([Result('key', '中文', sys.argv[2], 'text')], False))
"""
                reader, writer = os.pipe()
                os.close(reader)
                try:
                    result = subprocess.run(
                        [sys.executable, flags, '-c', source, str(Path(labctl.__file__).parent), badge],
                        stdout=writer, stderr=subprocess.PIPE, timeout=10,
                    )
                finally:
                    os.close(writer)
                self.assertEqual((result.returncode, result.stderr), (code, b''))

    def test_release_table_matches_the_machine_readable_manifest(self):
        pins = labctl.versions()
        out = io.StringIO()
        with patch.object(sys, 'argv', ['labctl', 'versions', '--markdown']), redirect_stdout(out):
            self.assertEqual(labctl.main(), 0)
        table = out.getvalue()
        for name in ('policy', 'runtime', 'personal_dav', 'projects_dav', 'student_operator',
                     'gpu_telemetry', 'cloud_apps', 'paper_receiver'):
            for value in pins[name].values():
                self.assertIn(f'`{value[:12]}`', table)
        for value in (pins['portal']['commit'][:12], pins['portal']['release'], pins['backend'],
                      pins['catalog'], *pins['templates'].values()):
            self.assertIn(f'`{value}`', table)
        for args in (['doctor', '--markdown'], ['versions', '--json', '--markdown']):
            with self.subTest(args=args), patch.object(sys, 'argv', ['labctl', *args]), \
                    patch.object(sys, 'stderr', io.StringIO()), self.assertRaises(SystemExit) as error:
                labctl.main()
            self.assertEqual(error.exception.code, 2)

    def test_paper_receiver_distinguishes_current_from_compatible_rollback(self):
        receiver = local.paper_receiver
        current = receiver.SOURCE.read_bytes()
        prior = b'previous receiver fixture'
        pins = labctl.versions()['paper_receiver']
        self.assertEqual(pins, {'digest': sha256(current).hexdigest(), 'rollback_digest': receiver.OLD})
        for body, expected in ((current, 'ok'), (prior, 'warn')):
            with (self.subTest(expected=expected),
                  patch.object(receiver, 'OLD', sha256(prior).hexdigest()),
                  patch.object(receiver, 'installed', return_value={receiver.MODULE: body})):
                result, = local.paper_version()
                self.assertEqual(result.status, expected)
                self.assertIn(sha256(body).hexdigest()[:12], result.detail)
                self.assertIn(pins['digest'][:12], result.detail)

    def test_student_operator_version_and_heartbeat(self):
        from r79 import consumer
        version = labctl.versions()['student_operator']['commit']
        self.assertRegex(version, '^[0-9a-f]{40}$')
        from r71.versions import STUDENT_INVENTORY
        service = consumer.entry(version, STUDENT_INVENTORY)
        for value, phase, expected in (
            (b'', 'complete', 'fail'),
            (consumer.entry(version, '0'*64), 'complete', 'fail'),
            (consumer.entry('b' * 40, 'a' * 64), 'complete', 'fail'),
            (service, 'complete', 'ok'),
            (service, 'running', 'ok'),
            (service, 'deferred', 'warn'),
        ):
            with (self.subTest(service_present=bool(value), phase=phase),
                  patch.object(consumer, 'read_cron', return_value=value),
                  patch.object(consumer, 'check_receipt'),
                  patch.object(local.operator_site, 'local_user'),
                  patch.object(local.operator_site, 'read'),
                  patch.object(consumer, 'status', return_value=phase) as status):
                result, = local.student_queue()
                self.assertEqual(result.status, expected)
                if value == service:
                    status.assert_called_once_with(version)
                else:
                    status.assert_not_called()

    def test_local_operator_path_error_precedes_heartbeat_and_sanitizes_errors(self):
        from r71.versions import STUDENT_OPERATOR, STUDENT_INVENTORY
        from r79 import consumer

        with (patch.object(consumer, 'read_cron', return_value=consumer.entry(STUDENT_OPERATOR, STUDENT_INVENTORY)),
              patch.object(consumer, 'check_receipt'), patch.object(local.operator_site, 'local_user'),
              patch.object(local.operator_site, 'read', side_effect=RuntimeError('/private/operator')) as profile,
              patch.object(consumer, 'status', return_value='complete') as status):
            row, = local.student_queue()
            self.assertEqual(row.status, 'fail')
            self.assertIn('operator_site.py', row.detail)
            self.assertNotIn('/private/', row.detail)
            status.assert_not_called()
            profile.side_effect = None
            status.side_effect = RuntimeError('/private/heartbeat')
            row, = local.student_queue()
            self.assertEqual(row.status, 'fail')
            self.assertIn('过期', row.detail)
            self.assertNotIn('/private/', row.detail)

    def test_heartbeat_does_not_hide_a_missing_controller_receipt(self):
        from r71.versions import STUDENT_OPERATOR, STUDENT_INVENTORY
        from r79 import consumer

        with (patch.object(consumer, 'read_cron', return_value=consumer.entry(STUDENT_OPERATOR, STUDENT_INVENTORY)),
              patch.object(consumer, 'check_receipt', side_effect=FileNotFoundError),
              patch.object(consumer, 'status', return_value='complete') as status):
            row, = local.student_queue()
            self.assertEqual(row.status, 'fail')
            self.assertIn('兼容回执', row.detail)
            status.assert_not_called()

    def test_summary_and_exit_code(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(labctl.output([Result('x', '测试', 'ok', '')], False), 0)
            self.assertEqual(labctl.output([Result('x', '测试', 'warn', '')], False), 1)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(labctl.output([Result('x', '测试', 'fail', '')], True), 2)
        self.assertEqual(json.loads(out.getvalue())['counts'], {'ok': 0, 'warn': 0, 'fail': 1})

    def test_brief_retains_all_counts_exit_status_and_diagnostic_order(self):
        rows = [Result('ok', '已通过', 'ok', 'ordinary'), Result('warn', '提醒', 'warn', 'warning'),
                Result('failed', '失败', 'fail', 'failure')]
        for n in (1, 2, 3):
            with redirect_stdout(io.StringIO()) as stream:
                code = labctl.output(iter(rows[:n]), False, brief=True)
            self.assertEqual(code, n - 1)
            self.assertNotIn('ordinary', stream.getvalue())
            self.assertIn(f'1 项通过，{int(n >= 2)} 项留意，{int(n == 3)} 项异常', stream.getvalue())
        self.assertLess(stream.getvalue().index('failure'), stream.getvalue().index('warning'))

    def test_brief_reports_inspect_the_same_services_and_reject_conflicting_formats(self):
        with (patch.object(labctl, 'cluster', return_value=[Result('c', '集群', 'ok', '')]),
              patch.object(labctl, 'local', return_value=[Result('l', '本机', 'warn', '核对')]),
              patch.object(labctl, 'access', return_value=[Result('a', '入口', 'ok', '')]),
              patch.object(sys, 'argv', ['labctl.py', 'doctor', '--brief']),
              redirect_stdout(io.StringIO()) as stream):
            self.assertEqual(labctl.main(), 1)
        self.assertIn('本机', stream.getvalue())
        self.assertIn('2 项通过，1 项留意，0 项异常', stream.getvalue())
        for args in (['doctor', '--json'], ['traffic'], ['versions']):
            with (patch.object(sys, 'argv', ['labctl.py', *args, '--brief']),
                  patch.object(sys, 'stderr', io.StringIO()), self.assertRaises(SystemExit)):
                labctl.main()

    def test_no_private_error_output(self):
        def failing():
            raise RuntimeError('private host response')
        result, = observe('case', '业务', failing, '核查')
        self.assertEqual(result.status, 'fail')
        self.assertNotIn('private', result.detail)

    def test_timestamps(self):
        now = datetime.now(timezone.utc)
        self.assertLess(age_seconds(now.isoformat(), now), 1)
        for raw in ('missing', None, '2026-10-01', (now + timedelta(hours=1)).isoformat()):
            self.assertGreater(age_seconds(raw, now), 1e9)

    def test_offline_addresses_and_near_expiry(self):
        problems = list(edge.certificate('a', '入口', '192.168.1.205', time.time() + 3600))
        self.assertEqual([p.status for p in problems], ['warn', 'warn'])

    def test_bad_connection_does_not_hide_other_services(self):
        with patch.object(edge, 'get', side_effect=TimeoutError('internal private message')):
            rows = list(edge.access())
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(r.status == 'fail' and 'internal' not in r.detail for r in rows))

    def test_partial_frontend_rollout(self):
        manifest = json.dumps({'source_ref': edge.PORTAL_REVISION, 'files': [
            dict(path='index.html', sha256='0' * 64)]}).encode()
        def response(blob):
            return 200, blob, edge.ENTRY, time.time() + 30 * 86400
        with patch.object(edge, 'get', side_effect=[response(b'/lab/assets/a'), response(manifest)]), \
             patch.object(edge, 'PORTAL_HASH', sha256(manifest).hexdigest()):
            self.assertEqual(list(edge.portal())[-1].status, 'fail')

    def test_version_difference_and_torn_release_require_different_actions(self):
        page = b'/lab/assets/prior.js'
        index = {'path':'index.html', 'sha256':sha256(page).hexdigest()}
        prior = json.dumps({'source_ref':'private metadata', 'files':[index]}).encode()
        ok, detail = edge.release_status(page, 200, prior)
        self.assertFalse(ok)
        self.assertIn('符合线上清单', detail)
        self.assertNotIn('private', detail)
        self.assertIn('清单与首页不匹配', edge.release_status(b'partial', 200, prior)[1])
        self.assertIn('HTTP 503', edge.release_status(page, 503, prior)[1])
        for body in [b'not JSON', b'[]', json.dumps({'files':[index,index]}).encode()]:
            self.assertIn('格式异常', edge.release_status(page, 200, body)[1])
        with patch.object(edge, 'PORTAL_HASH', sha256(prior).hexdigest()):
            self.assertIn('源码版本', edge.release_status(page, 200, prior)[1])

    def test_entrypoint_error_hints_do_not_expose_exception_details(self):
        for error, hint in [(socket.gaierror, '域名解析'), (ssl.SSLCertVerificationError, '证书校验'),
                            (TimeoutError, '超时'), (ConnectionRefusedError, '连接被拒绝'),
                            (ValueError, '格式异常'), (ssl.SSLError, 'HTTPS 握手')]:
            with self.subTest(error=error), patch.object(edge, 'get', side_effect=error('private diagnostic')):
                row = next(edge.access())
                self.assertEqual(row.status, 'fail')
                self.assertIn(hint, row.detail)
                self.assertNotIn('private', row.detail)

    def test_release_drift_names_only_affected_components(self):
        kube = Mock()
        kube.get.side_effect = [cluster.CURRENT.controller.digest + '\ttrue\ttrue',
                                'old\ttrue\ttrue\ttrue\t' + cluster.CATALOG, 'old-portal']
        release, flags = cluster.releases(kube)
        self.assertEqual((release.status, flags.status), ('fail', 'ok'))
        self.assertIn('门户、Policy', release.detail)
        self.assertNotIn('Runtime', release.detail)
        self.assertNotIn('镜像目录', release.detail)

    def test_member_login_switch_and_mount_must_match(self):
        complete = '/etc/lab-members\t/etc/lab-members\tlab-student-sync\ttoken pilot='
        for flag, path, status in [('true', complete, 'ok'), ('false', complete, 'fail'), ('true', '', 'fail'),
                                   ('true', complete+'LAB_POLICY_STUDENT_PILOT', 'fail'),
                                   ('true', '/etc/lab-members\t/etc/lab-members', 'fail')]:
            with self.subTest(flag=flag, path=path):
                kube = Mock()
                kube.get.side_effect = ['--oidc-allow-signups=' + flag, path]
                result, = cluster.member_setup(kube)
                self.assertEqual(result.status, status)
                self.assertTrue(all(call.args[0] == 'deployment' for call in kube.get.call_args_list))

    def test_expected_cordon_only_on_control02(self):
        conditions = [{'type': name, 'status': 'True' if name == 'Ready' else 'False'}
                      for name in ['Ready', 'MemoryPressure', 'DiskPressure', 'PIDPressure']]
        items = [dict(metadata=dict(name=name), spec={'unschedulable': name == 'lab-control-02'},
                      status={'conditions': conditions, 'allocatable': {'nvidia.com/gpu': '2'}})
                 for name in ['lab-control-01', 'lab-control-02', 'lab-t4-01', 'lab-t4-02']]
        from training_catalog import profiles
        for item in items[:2]:
            item['status']['allocatable'] = {}
        for item in items[2:]:
            item['metadata']['labels'] = {
                'kubernetes.io/hostname': item['metadata']['name'], 'lab.example/role': 'compute',
                'lab.example/pool': 'gpu-standard', 'lab.example/gpu-model': 'Tesla-T4',
            }
            item['status']['images'] = [{'names': ['lab.local/gpu-dev@' + profiles()[0]['image_digest']]}]
        self.assertTrue(all(r.status == 'ok' for r in cluster.nodes(items)))
        items[2]['status']['allocatable']['nvidia.com/gpu'] = '1'
        items[3]['status']['allocatable']['nvidia.com/gpu'] = '3'
        self.assertEqual([r.key for r in cluster.nodes(items) if r.status == 'fail'], ['cards'])
        items[1]['spec']['unschedulable'] = False
        items[2]['status']['allocatable'] = {}
        self.assertEqual([r.key for r in cluster.nodes(items) if r.status == 'fail'], ['scheduling', 'cards'])

    def test_partial_rollout(self):
        rows = [[ns, name, node, *(['1'] * 6)] for (ns, name), node in cluster.SERVICES.items()]
        self.assertEqual(next(cluster.workloads(rows)).status, 'ok')
        rows[-1][-1] = '0'
        self.assertEqual(next(cluster.workloads(rows)).status, 'fail')
        self.assertEqual(next(cluster.workloads(rows[:-1])).status, 'fail')

    def test_context_mismatch_never_reads_resources(self):
        with patch.object(cluster, 'command', return_value='stage\tother-cluster') as mock:
            self.assertEqual(next(cluster.cluster()).status, 'fail')
        self.assertEqual(mock.call_count, 1)
        self.assertEqual(mock.call_args.args[0], 'config')

    def test_backup_marker_skips_partial_files_and_links(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            stamp = '20261220T141501234567'
            sample = root / stamp
            sample.mkdir()
            (sample / 'manifest.aes').write_bytes(b'fixture')
            (root / '20261221T141501234567').mkdir()
            (root / '20261222T141501234567').symlink_to(sample, target_is_directory=True)
            self.assertEqual(local.last_marker(root, True).strftime('%Y%m%dT%H%M%S%f'), stamp)
            self.assertIsNone(local.last_marker(root, False))

    def test_only_permanently_stopped_legacy_observer_is_clear(self):
        for load, state, active, expected in [
            ('not-found', '', 'inactive', 'ok'),
            ('masked', 'masked', 'inactive', 'ok'),
            ('loaded', 'disabled', 'inactive', 'ok'),
            ('loaded', 'enabled', 'inactive', 'warn'),
            ('loaded', 'disabled', 'active', 'warn'),
            ('loaded', 'enabled', 'activating', 'warn'),
            ('loaded', 'disabled', 'failed', 'warn'),
            ('not-found', '', 'active', 'warn'),
            ('error', 'disabled', 'inactive', 'warn'),
        ]:
            with self.subTest(load=load, state=state, active=active):
                result = local.retired_observer(dict(LoadState=load, UnitFileState=state, ActiveState=active))
                self.assertEqual(result.status, expected)
        self.assertEqual(local.retired_observer({}).status, 'warn')

    @patch.object(local, 'run')
    def test_retired_observer_shares_systemd_read(self, run):
        run.return_value = ('Id=lab-storage-observer-longhorn.service\nLoadState=loaded\n'
                            'UnitFileState=disabled\nActiveState=inactive')
        results = {item.key: item for item in local.timers()}
        run.assert_called_once()
        self.assertEqual(run.call_args.args[:2], ('systemctl', 'show'))
        self.assertEqual(run.call_args.args.count(local.OLD_PLACEMENT), 1)
        self.assertEqual(results['old_placement'].status, 'ok')
        self.assertEqual(results['daemon'].status, 'fail')

    def test_timer_status(self):
        units = {s + '.service': dict(LoadState='loaded', UnitFileState='enabled', ActiveState='active',
                                       ExecMainStatus='0', Result='success') for s in local.ALWAYS + local.TIMERS}
        for timer in local.TIMERS:
            units[timer + '.timer'] = units[timer + '.service'].copy()
            units[timer + '.service']['ActiveState'] = 'inactive'
        self.assertTrue(all(v.status == 'ok' for v in local.unit_checks(units)))
        units['lab-paper-v2.service']['Result'] = 'exit-code'
        self.assertIn('lab-paper-v2', list(local.unit_checks(units))[-1].detail)

    @patch.object(local.os, 'statvfs', return_value=Mock(f_files=1000, f_favail=870))
    def test_capacity_uses_df_rounding_and_free_space(self, _stat):
        for free, expected in [(210, 'ok'), (209, 'warn'), (109, 'fail')]:
            with patch.object(local.shutil, 'disk_usage', return_value=(1050 << 30, (1000-free) << 30, free << 30)):
                check = local.disk('/', 'root', '系统盘')
                self.assertEqual(check.status, expected)
        with patch.object(local.shutil, 'disk_usage', return_value=(30 << 30, 20 << 30, 10 << 30)):
            self.assertEqual(local.disk('/', 'root', '系统盘').status, 'fail')


class ReceiptHealth(unittest.TestCase):

    def test_binding_faults_do_not_depend_on_backup_results(self):
        for reason in ('shared', 'invalid', 'reused', 'changed', 'unconfirmed', 'ok'):
            with self.subTest(reason=reason):
                counts = dict(total=1, shared=0, invalid=0, reused=0, changed=0, unconfirmed=0, ok=0)
                counts[reason] = 1
                row, = storage.binding_check(counts)
                self.assertEqual(row.key, 'home_bindings')
                self.assertEqual(row.status, 'ok' if reason == 'ok' else 'fail')
        for value in (0, 2, True, '1', -1):
            with patch.dict(counts, total=value), self.assertRaises(ValueError):
                list(storage.binding_check(counts))

    def test_placement_does_not_use_backup_freshness(self):
        for reason in ('current', 'initial', 'stale', 'missing', 'invalid'):
            counts = dict(total=1, current=0, initial=0, missing=0, stale=0, invalid=0)
            counts[reason] = 1
            row, = storage.location_check(counts)
            self.assertEqual(row.key, 'home_locations')
            self.assertEqual(row.status, {'invalid': 'fail', 'stale': 'warn', 'missing': 'warn'}.get(reason, 'ok'))
        for value in (0, 2, True, '1', -1):
            with patch.dict(counts, total=value), self.assertRaises(ValueError):
                list(storage.location_check(counts))

    def test_one_read_does_not_mask_the_other_result(self):
        healthy = {
            'bindings': dict(total=0, shared=0, invalid=0, reused=0, changed=0, unconfirmed=0, ok=0),
            'receipts': dict(total=1, current=1, initial=0, pending=0, missing=0, stale=0, failed=0, late=0),
        }
        healthy['locations'] = dict(total=1, current=1, initial=0, stale=0, missing=0, invalid=0)
        for invalid, expected in [('bindings', ['fail', 'ok', 'ok']), ('receipts', ['ok', 'fail', 'ok']),
                                  ('locations', ['ok', 'ok', 'fail'])]:
            kube = Mock()
            kube.home_receipts.return_value = {**healthy, invalid: {'private': 'detail'}}
            rows = list(storage.home_checks(kube))
            kube.home_receipts.assert_called_once()
            self.assertEqual([row.status for row in rows], expected)
            self.assertNotIn('private', repr(rows))
        for incomplete in (None, {}, [], {**healthy, 'name': 'private'}):
            kube.home_receipts.return_value = incomplete
            with self.assertRaises(ValueError):
                list(storage.home_checks(kube))

    def test_independent_of_backup_list(self):
        for key, expected in (
            ('current', 'ok'), ('initial', 'ok'), ('pending', 'warn'),
            ('failed', 'fail'), ('missing', 'fail'), ('late', 'fail'), ('stale', 'fail'),
        ):
            counts = dict(total=1, current=0, initial=0, pending=0, missing=0, stale=0, failed=0, late=0)
            counts[key] = 1
            with self.subTest(key=key):
                row, = storage.receipt_check(counts)
                self.assertEqual((row.key, row.status), ('home_receipts', expected))
        for value in (0, 2, True, '1', -1):
            with patch.dict(counts, total=value), self.assertRaises(ValueError):
                list(storage.receipt_check(counts))

    def test_pinned_context_read_only_and_redacted(self):
        kube = cluster.Cluster.__new__(cluster.Cluster)
        kube.context = 'local-example'
        with patch.object(cluster, 'command', return_value='{}') as cmd:
            self.assertEqual(kube.home_receipts(), {})
        args = cmd.call_args.args
        self.assertEqual(args[:2], ('--context', kube.context))
        self.assertEqual(args[2:-1], cluster.policy_summary.READ)
        query = args[-1]
        self.assertTrue(query.startswith('BEGIN READ ONLY;') and query.endswith('ROLLBACK;'))
        self.assertIn('home_backup_scheduled', query)
        self.assertIn('home_storage_locations', query)
        self.assertIn('home_identities', query)
        self.assertIn('storage_tasks', query)
        self.assertIn('student_exchange_volumes', query)
        cmd.assert_called_once()
        with patch.object(cluster, 'command', side_effect=RuntimeError('private contents')):
            result, = observe('home_checks', 'test', lambda: storage.home_checks(kube), 'read failed')
        self.assertEqual(result.status, 'fail')
        self.assertNotIn('private', result.detail)


class StudentStorage(unittest.TestCase):
    def setUp(self):
        self.claims = [('coder-u-test', 'pvc', 'lab-home-longhorn', 'pv', 'Bound'),
                       ('lab-python-index', 'cache', 'lab-home-longhorn', 'tmp', 'Bound')]
        meta = {'name': 'vol1', 'labels': {'recurring-job-group.longhorn.io/coder-home': 'enabled'}}
        self.now = datetime.now(timezone.utc)
        status = dict(state='detached', robustness='unknown', lastBackupAt=self.now.isoformat(),
                      kubernetesStatus=dict(namespace='coder-u-test', pvcName='pvc', pvName='pv'))
        self.volume = dict(metadata=meta, status=status, spec=dict(size='1024', backupTargetName='nas-main'))
        labels = {'RecurringJob': 'coder-home-daily', 'lab.example/purpose': 'coder-home-daily',
                  'KubernetesStatus': json.dumps(status['kubernetesStatus'])}
        self.backup = dict(metadata=dict(uid='uid', name='backup'),
                           spec=dict(snapshotName='snap', labels=labels.copy()),
                           status=dict(state='Completed', progress=100, labels=labels, snapshotName='snap',
                                       backupCreatedAt=self.now.isoformat(), snapshotCreatedAt=self.now.isoformat(),
                                       volumeName='vol1', volumeSize='1024',
                                       backupTargetName='nas-main'))
        self.backups = [self.backup]

    def failed(self):
        results = storage.volume_checks(self.claims, [self.volume], self.backups, self.now)
        return [r.key for r in results if r.status == 'fail']

    def test_scheduling_confirms_current_binding_even_when_detached(self):
        kube = Mock()
        status = self.volume['status']
        scheduled = {'type': 'Scheduled', 'status': 'True'}
        status['conditions'] = [scheduled]
        for marker, condition, expected in (
            ('clear', 'True', 'ok'), ('', 'True', 'warn'), ('reported', 'True', 'warn'),
            ('clear', 'False', 'warn'), ('clear', 'Unknown', 'warn')
        ):
            with self.subTest(marker=marker, condition=condition):
                kube.get.return_value = f'pv\tlab-home-longhorn\t{marker}\ntmp\tlab-home-longhorn\treported\n'
                scheduled['status'] = condition
                item, = storage.scheduling(kube, self.claims, [self.volume])
                self.assertEqual(item.status, expected)
                self.assertNotIn('coder-u-test', item.detail)
        kube.get.assert_called_with('pv', output=storage.SCHEDULING)

    def test_scheduling_ambiguous_claims_and_unknown_condition(self):
        kube = Mock()
        kube.get.return_value = 'pv\tlab-home-longhorn\tclear\n'
        self.volume['status']['conditions'] = [{'type': 'Scheduled', 'status': 'True'}]
        for volumes in ([], [self.volume, self.volume]):
            item, = storage.scheduling(kube, self.claims, volumes)
            self.assertEqual(item.status, 'warn')
        self.volume['status']['conditions'] = []
        item, = storage.scheduling(kube, self.claims, [self.volume])
        self.assertEqual(item.status, 'warn')
        for text in ('pv\tlab-home-longhorn\tprivate\n', kube.get.return_value * 2):
            kube.get.return_value = text
            with self.assertRaisesRegex(ValueError, 'ambiguous'):
                list(storage.scheduling(kube, self.claims, [self.volume]))

    def test_dormant_disks_and_failure(self):
        self.assertEqual(self.failed(), [])
        self.volume['status']['state'] = 'attached'
        self.assertEqual(self.failed(), ['volumes'])
        self.volume['status']['robustness'] = 'healthy'
        self.assertEqual(self.failed(), [])
        self.volume['status']['robustness'] = 'faulted'
        self.assertEqual(self.failed(), ['volumes'])

    def test_binding_and_backup(self):
        del self.volume['status']['lastBackupAt']
        self.backups = []
        self.assertEqual(self.failed(), ['backup_coverage'])
        self.volume['metadata']['creationTimestamp'] = self.now.isoformat()
        self.assertEqual(self.failed(), [])
        self.volume['metadata']['labels'] = {}
        self.assertEqual(self.failed(), ['backup_coverage'])
        self.volume['status']['kubernetesStatus']['pvName'] = 'previous'
        self.assertEqual(self.failed(), ['volumes', 'backup_coverage'])

    def test_manual_copy_or_old_binding_is_not_daily_evidence(self):
        self.assertEqual(self.failed(), [])
        for key, value in (
            ('state', 'Pending'), ('progress', 90), ('snapshotName', 'other'), ('backupTargetName', 'default'),
            ('volumeName', 'other'), ('snapshotCreatedAt', (self.now - timedelta(hours=28)).isoformat()),
            ('labels', {'RecurringJob': 'manual'}), ('labels', None),
        ):
            with self.subTest(key=key), patch.dict(self.backup['status'], {key: value}):
                self.assertEqual(self.failed(), ['backup_coverage'])
        labels = self.backup['spec']['labels']
        for raw in ('', '{}', 'null', '[]', '{"namespace":"previous","pvcName":"pvc","pvName":"pv"}'):
            with patch.dict(labels, KubernetesStatus=raw):
                self.assertEqual(self.failed(), ['backup_coverage'])
        self.assertEqual(self.failed(), [])

    def test_old_size_is_not_current_coverage(self):
        self.volume['spec']['size'] = '2048'
        self.assertEqual(self.failed(), ['backup_coverage'])
        current = dict(self.backup, metadata=dict(uid='new', name='new'),
                       status=dict(self.backup['status'], volumeSize='2048'))
        self.backups.append(current)
        self.assertEqual(self.failed(), [])
        self.backups.reverse()
        self.assertEqual(self.failed(), [])
        for invalid in ('', None, '0', '001', '-1', '١', 2048, '9223372036854775808'):
            with self.subTest(invalid=invalid), patch.dict(self.volume['spec'], size=invalid):
                self.assertEqual(self.failed(), ['backup_coverage'])
        with patch.dict(self.volume['spec'], backupTargetName='secondary'):
            self.assertEqual(self.failed(), ['backup_coverage'])

    def test_incomplete_evidence(self):
        for item, key, value in (
            ('metadata', 'uid', ''), ('metadata', 'name', ''),
            ('status', 'error', 'failed'), ('status', 'backupCreatedAt', None),
            ('status', 'backupCreatedAt', (self.now + timedelta(seconds=1)).isoformat()),
            ('status', 'backupCreatedAt', (self.now - timedelta(seconds=1)).isoformat()),
        ):
            with self.subTest(key=key), patch.dict(self.backup[item], {key: value}):
                self.assertEqual(self.failed(), ['backup_coverage'])

    def test_schedule_requires_real_execution(self):
        rules, jobs = [], []
        for name, group in storage.DAILY.items():
            cron = '5 18 * * *' if group == 'coder-home' else '35 18 * * *'
            rules.append(dict(metadata=dict(name=name), spec=dict(
                cron=cron, groups=[group], task='backup-force-create', retain=7,
                labels={'lab.example/purpose': name})))
            jobs.append(dict(metadata=dict(name=name), spec=dict(schedule=cron),
                             status=dict(lastSuccessfulTime=self.now.isoformat())))
        self.assertEqual(storage.schedules(rules, jobs, self.now).status, 'ok')
        jobs[1]['spec']['suspend'] = True
        self.assertEqual(storage.schedules(rules, jobs, self.now).status, 'fail')
        self.assertEqual(storage.schedules(rules, jobs[:1], self.now).status, 'fail')


if __name__ == '__main__':
    unittest.main()

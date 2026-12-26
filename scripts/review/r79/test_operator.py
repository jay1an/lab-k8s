"""Service choices, graduation interlocks and retention. No privileged clients."""

from contextlib import ExitStack
from pathlib import Path
import sys
import json
import unittest
from unittest.mock import Mock, patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations' / 'r79'))
import worker
import student_access as access
import student_control as control
import student_cloud as cloud
import student_disks as disks
import student_identity as identity


def ident():
    return str(uuid.uuid4())


class StudentOperator(unittest.TestCase):
    def setUp(self):
        self.state = dict(
            id=ident(),
            username='student-79',
            actor=ident(),
            lease=ident(),
            revision=1,
            idp_id=ident(),
            coder_user_id=ident(),
            stage='queued',
            active=True,
            enrolled=True,
            home_ready=True,
            busy=False,
            storage_busy=False,
            volume='pvc-' + ident(),
            uid=222222,
            settings=dict(gpus=1, exchange=True, projects=True),
            observed=dict(training=False, exchange=False, projects=False),
        )
        self.post = Mock(return_value=dict(ok=True, binding=None))
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        for key in ('identity', 'cloud', 'disks', 'training'):
            setattr(self, key, self.stack.enter_context(patch.object(worker, key)))
        self.cloud.reconcile.return_value = 'active'
        self.identity.lookup.return_value = self.state['coder_user_id']
        self.directory = self.identity.Directory.return_value

    def run_task(self, **overrides):
        job = control.Job(self.post, dict(self.state, **overrides))
        worker.reconcile(job)
        return job

    def test_no_silent_adoption(self):
        with self.assertRaises(control.Guard):
            self.run_task(legacy=True)
        self.identity.Directory.assert_not_called()
        self.post.assert_not_called()

    def test_no_owner_wait_and_no_compute_actions(self):
        self.state['settings']['advisors'] = ['c' * 64]
        self.identity.lookup.return_value = None
        self.cloud.reconcile.return_value = 'absent'
        job = self.run_task(coder_user_id=None)
        self.assertEqual(job.stage, 'cloud')
        self.disks.grant.assert_not_called()
        self.training.install.assert_not_called()

    def test_unready_disk_never_grants_training_or_storage(self):
        job = self.run_task(home_ready=False)
        self.assertEqual(job.stage, 'disk')
        self.disks.grant.assert_not_called()
        self.training.install.assert_not_called()

    def test_wait_cloud_still_grants_workspace_access(self):
        self.cloud.reconcile.return_value = 'absent'
        job = self.run_task()
        self.assertEqual(job.stage, 'cloud')
        self.training.install.assert_called_once_with(job)
        self.disks.grant.assert_called_once_with(job, None, False)

    def test_shared_student_access_cases(self):
        path = control.ROOT / 'services/lab-policy/internal/model/testdata/student_access_cases.json'
        for case in json.loads(path.read_bytes()):
            settings = dict(case['input'], projects=False, exchange=False)
            with self.subTest(name=case['name']):
                if case['valid']:
                    self.assertEqual(control.training_permission(settings), case['can_train'])
                else:
                    with self.assertRaises(control.Guard):
                        control.training_permission(settings)
        for keys in (
            ['invalid'],
            ['a' * 64] * 2,
            [f'{i:064x}' for i in range(control.ACCESS['max_advisors'] + 1)],
        ):
            with self.assertRaises(control.Guard):
                control.training_permission(dict(self.state['settings'], advisors=keys))

    def test_job_permissions_do_not_grant_workspace_cards(self):
        for mode in ('single', 'approval'):
            self.training.reset_mock()
            job = self.run_task(settings=dict(gpus=0, training=mode, exchange=False, projects=False))
            self.training.install.assert_called_once_with(job)
            self.disks.grant.assert_not_called()
            self.assertEqual(job.stage, 'ready')
        for cards, mode in ((1, 'single'), (0, 'unknown'), (False, 'approval')):
            with self.assertRaises(control.Guard):
                self.run_task(settings=dict(gpus=cards, training=mode, exchange=False, projects=False))

    def test_full_service(self):
        job = self.run_task()
        self.training.install.assert_called_once_with(job)
        self.disks.grant.assert_called_once_with(job, None, True)
        self.assertEqual(job.stage, 'ready')
        with self.assertRaises(control.Guard):
            job.report('graduated')

    def test_graduation_needs_two_passes(self):
        check = self.run_task(retirement='checking')
        self.identity.idle.assert_called_once()
        self.assertEqual(check.stage, 'retiring')
        self.directory.disable.assert_not_called()
        self.disks.withdraw.assert_not_called()
        self.identity.suspend.assert_not_called()
        self.cloud.disable.assert_not_called()
        row = self.run_task(retirement='retiring', active=False)
        self.directory.disable.assert_called_once_with(row)
        self.identity.suspend.assert_called_once()
        self.training.withdraw.assert_called_once_with(row)
        self.cloud.disable.assert_called_once_with(row)
        self.disks.withdraw.assert_called_once_with(row, None, retiring=True)
        self.assertEqual(self.disks.home.call_count, 3)
        self.assertEqual(row.stage, 'graduated')
        self.assertEqual(self.cloud.check_papers.call_count, 2)
        self.assertTrue(self.post.call_args.kwargs['papers_clear'])

    def test_paper_guard_before_any_revocation(self):
        for code in (
            'papers_review',
            'papers_returned',
            'papers_queued',
            'papers_failed',
            'papers_unavailable',
        ):
            self.cloud.check_papers.side_effect = control.Guard(code)
            for stage in ('checking', 'retiring'):
                with self.assertRaisesRegex(control.Guard, code):
                    self.run_task(retirement=stage, active=stage == 'checking')
        self.directory.disable.assert_not_called()
        self.disks.withdraw.assert_not_called()
        self.identity.suspend.assert_not_called()
        for operation in self.post.call_args_list:
            self.assertEqual(operation.args, ('exchange',))
            self.assertEqual(operation.kwargs.get('action'), 'read')

    def test_busy_stops_before_disable(self):
        self.identity.idle.side_effect = control.Guard('running')
        for stage in ('checking', 'retiring'):
            with self.assertRaises(control.Guard):
                self.run_task(retirement=stage, active=stage == 'checking')
        self.directory.disable.assert_not_called()
        self.identity.suspend.assert_not_called()
        self.disks.withdraw.assert_not_called()
        self.cloud.disable.assert_not_called()

    def test_replaced_home_no_graduation(self):
        self.disks.home.side_effect = control.Guard('storage')
        with self.assertRaises(control.Guard):
            self.run_task(retirement='checking')
        self.directory.disable.assert_not_called()
        self.identity.suspend.assert_not_called()
        self.post.assert_not_called()

    def test_resume_failure_is_not_a_receipt(self):
        self.cloud.disable.side_effect = control.Guard('unavailable', retry=True)
        with self.assertRaises(control.Guard):
            self.run_task(retirement='retiring', active=False)
        self.assertFalse(any(c.kwargs.get('stage') == 'graduated' for c in self.post.call_args_list))

    def test_partial_failure_retains_verified_advisor_receipt(self):
        key = '7' * 64
        self.state['settings']['advisors'] = [key]

        def advisor(job, directory):
            job.observed['advisors'] = [key]
            return 'active'

        self.cloud.reconcile.side_effect = advisor
        self.disks.grant.side_effect = control.Guard('storage', retry=True)
        self.post.side_effect = lambda endpoint, **kwargs: (
            {'task': self.state} if endpoint == 'claim' else {'ok': True, 'binding': None}
        )
        with patch.object(worker, 'policy') as policy, patch.object(worker, 'trace'):
            policy.return_value.__enter__.return_value = self.post
            self.assertEqual(worker.one(), 4)
        report = self.post.call_args.kwargs
        self.assertEqual((report['stage'], report['issue']), ('retry', 'storage'))
        self.assertEqual(report['observed']['advisors'], [key])
        self.assertFalse(report['observed']['exchange'])

    def test_wrong_subject_or_renamed_coder_never_mutates(self):
        job = control.Job(self.post, self.state)
        for row in ((ident(), job.user, False), (job.owner, 'other', False), (job.owner, job.user, True)):
            with (
                patch.object(identity, 'links', return_value={job.sub: row}),
                self.assertRaises(control.Guard),
            ):
                identity.lookup(job)

    def test_pending_workspace_and_batch_job(self):
        job = control.Job(self.post, self.state)
        record = dict(owner_id=job.owner, latest_build=dict(status='pending'))
        with patch.object(identity, 'coder_read', return_value=dict(workspaces=[record], count=1)):
            with self.assertRaisesRegex(control.Guard, 'running'):
                identity.idle(job, job.owner)
            record['latest_build']['status'] = 'stopped'
            with (
                patch.object(identity, 'namespace', return_value=dict(metadata={})),
                patch.object(identity, 'get', side_effect=[dict(items=[]), dict(items=[dict(status={})])]),
                self.assertRaisesRegex(control.Guard, 'running'),
            ):
                identity.idle(job, job.owner)

    def test_mentor_cas_and_same_subject_retry(self):
        job = control.Job(self.post, self.state)
        teacher = '2' * 64
        job.settings['advisors'] = [cloud.advisor_key(teacher)]
        current = dict(exists=True, active=True, advisors=['1' * 64])
        with (
            patch.object(cloud, 'operator', return_value=ident()),
            patch.object(cloud, 'links', return_value={}),
            patch.object(cloud, 'resolve', return_value=[teacher]),
            patch.object(cloud, 'cloud', return_value=current) as cli,
        ):
            with self.assertRaisesRegex(control.Guard, 'changed'):
                cloud.reconcile(job, None)
            current['advisors'] = [teacher]
            self.assertEqual(cloud.reconcile(job, None), 'active')
            self.assertEqual(job.observed['advisors'], job.settings['advisors'])
            self.assertTrue(all(len(c.args) == 2 for c in cli.call_args_list))

    def test_retained_disk_mismatch(self):
        student = control.Job(self.post, self.state)
        row = dict(
            nc_uid=cloud.mapped(student.sub),
            coder_uuid=student.owner,
            posix_uid=self.state['uid'],
            storage_id='5' * 32,
            generation=3,
            retained_uid=ident(),
        )
        with patch.object(disks, 'get') as fetch:
            with self.assertRaisesRegex(control.Guard, 'identity'):
                disks.verify_record(student, dict(row, nc_uid='9' * 64))
            fetch.assert_not_called()
            fetch.return_value = dict(
                metadata=dict(uid=ident(), labels={control.LAB + 'owner-id': student.owner}),
                spec=dict(volumeName='pvc-' + ident()),
                status=dict(phase='Bound'),
            )
            with self.assertRaisesRegex(control.Guard, 'storage'):
                disks.verify_record(student, row)


class SyncScope(unittest.TestCase):
    def test_only_policy(self):
        env = []
        item = {'spec': dict(containers=[dict(env=env)])}
        access.sync_mount(item, False)
        access.sync_mount(item, True, change=True)
        self.assertEqual(env, [access.REFERENCE])
        access.sync_mount(item, True, pilot=True, change=True)
        self.assertEqual(env, [access.REFERENCE, access.PILOT])
        access.sync_mount(item, True, change=True)
        self.assertEqual(env, [access.REFERENCE])
        access.sync_mount(item, False, change=True)
        self.assertEqual(env, [])
        env.append(dict(name=access.ENV, value='unsafe'))
        with self.assertRaises(ValueError):
            access.sync_mount(item, True)

    def test_never_overwrite_secret(self):
        api = Mock(return_value='{"metadata":{}}')
        with self.assertRaises(ValueError):
            access.ensure(api, 'stage')
        self.assertEqual(api.call_count, 1)


if __name__ == '__main__':
    unittest.main()

"""Converge explicitly requested student services on lab-control-01.

Each claim carries its own immutable identity through every delivery step.
The only source of mutation requests is Policy's authenticated, leased queue.
"""

import argparse
import fcntl
from pathlib import Path
import subprocess
import sys
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
from student_control import CONTROL, Guard, Job, ROOT, STATE, check, context, policy, uid
import student_cloud as cloud
import student_disks as disks
import student_identity as identity
import student_training as training
import student_projects as projects
from dav_rotation import Rotation, dav


def reconcile(job):
    task = job.task
    # No adoption of pre-portal accounts. Never select a target by login name.
    check(not task.get('legacy'), 'identity')
    # A power loss can release the process lock during a certificate change.
    # Leave that owner's mounts alone until the recorded identity is restored.
    target = CONTROL / 'target'
    if job.owner and dav.journal(target).exists():
        check(Rotation.load(target).endpoint.namespace != job.ns, 'mount', retry=True)
    directory = identity.Directory()
    retirement = task.get('retirement')
    directory.check(job.sub, job.user, 'student', closing=retirement == 'retiring')
    owner = identity.lookup(job, closing=bool(retirement))
    if retirement:
        return retire(job, directory, owner)
    if job.owner:
        check(task['active'], 'permission')
    waiting = None
    wants = job.settings
    independent = wants['projects'] and not wants['exchange']
    need_disk = wants['exchange'] or independent or job.training
    if need_disk and not job.owner:
        waiting = 'portal'
    elif need_disk:
        check(task['enrolled'], 'permission')
        if not task['home_ready']:
            waiting = 'disk'
    # An advisor can be assigned even if no compute profile was selected.
    needs_cloud = (
        wants['exchange']
        or wants['projects']
        or job.observed['projects']
        or task.get('project_view')
        or job.observed['exchange']
        or wants.get('advisors')
        or job.observed.get('advisors')
    )
    status = cloud.reconcile(job, directory) if needs_cloud else 'absent'
    if job.owner:
        if not job.training:
            training.withdraw(job)
        elif not waiting and not job.observed['training']:
            training.install(job)
        if task.get('project_view') and not independent:
            projects.withdraw(job)
        record = job.exchange()
        if not wants['exchange']:
            if record and record['enabled']:
                identity.idle(job, owner)
            disks.withdraw(job, record)
            if independent and status != 'absent' and not waiting:
                projects.grant(job)
        elif not waiting:
            # A first Cloud login is not required to access /exchange in Coder.
            if status != 'absent' or not record or record['phase'] != 'ready' or task['stage'] == 'retry':
                disks.grant(job, record, status != 'absent')
    if not waiting and status == 'absent' and needs_cloud:
        waiting = 'cloud'
    if status == 'teacher' or (status == 'absent' and wants.get('advisors') and waiting == 'portal'):
        waiting = 'teacher' if status == 'teacher' else 'cloud'
    job.wait(waiting or 'ready')


def retire(job, directory, owner):
    check(not job.task['storage_busy'], 'storage', retry=True)
    identity.idle(job, owner)
    if job.owner:
        disks.home(job)
        disk = job.exchange()
        if disk:
            disks.verify_record(job, disk)
    # Check and briefly reserve submission before freezing Policy. Repeat after
    # every new lease, including after a worker restart or a partial retirement.
    cloud.check_papers(job)
    if job.task['retirement'] == 'checking':
        # A busy account requires a fresh graduation confirmation from an admin.
        return job.report('retiring', idle=True, papers_clear=True)
    check(job.task['retirement'] == 'retiring' and not job.task['active'], 'changed')
    job.report('renew')
    directory.disable(job)
    # Resolve again in case the student completed a first Coder login during the check.
    owner = identity.lookup(job, closing=True)
    identity.idle(job, owner)
    identity.suspend(job, owner)
    if job.owner:
        training.withdraw(job)
        if job.task.get('project_view'):
            projects.withdraw(job)
        disks.withdraw(job, disk, retiring=True)
    cloud.reconcile(job, directory, retire=True)
    cloud.disable(job)
    identity.idle(job, owner)
    if job.owner:
        disks.home(job)
    job.report(
        'graduated',
        identity_closed=True,
        mounts_closed=True,
        idle=True,
        papers_clear=True,
        data_retained=True,
    )


def trace(error):
    # No raw response, token, student name, URL, user path, or exception text.
    frames = traceback.extract_tb(error.__traceback__)
    location = ' '.join(Path(f.filename).name + '@' + str(f.lineno) for f in frames[-6:])
    print('Student services', type(error).__name__, location, file=sys.stderr)


def one(selected=None):
    with policy() as post:
        data = post('claim', **({'id': uid(selected)} if selected else {}))['task']
        if data is None:
            return 0
        job = Job(post, data)
        print(
            'Claim',
            job.key['id'][:8],
            'revision',
            job.key['revision'],
            'stage',
            data['stage'],
            flush=True,
        )
        try:
            reconcile(job)
        except (Exception, SystemExit) as error:
            trace(error)
            if job.finished:
                raise
            issue = error if isinstance(error, Guard) else Guard('unavailable', retry=True)
            stage = 'retry' if issue.retry else 'blocked'
            # Preserve successful independent changes on partial failure.
            # Otherwise a later change of advisor could compare against the
            # previous revision and reject the worker's own verified binding.
            fields = {} if job.task.get('retirement') else {'observed': job.observed}
            job.report(stage, issue=issue.issue, **fields)
            print('Deferred', stage, issue.issue)
            return 4
        check(job.finished)
        print('PASS student services', job.stage)
        return 5 if job.stage == 'retiring' else 3


def drain(selected=None):
    # Do not run another release in the middle of a storage or identity operation.
    locks = (STATE / 'worker.lock', CONTROL / 'target/r71/backend.lock')
    locks[1].parent.mkdir(exist_ok=True)
    with locks[0].open('a') as single, locks[1].open('a') as deployment:
        try:
            fcntl.flock(single, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(deployment, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Student services busy')
            return 0
        failed = False
        for _ in range(2 if selected else 12):
            cmd = [sys.executable, '-IBu', __file__, '--next']
            if selected:
                cmd += ['--case', uid(selected)]
            result = subprocess.run(cmd, cwd=ROOT)
            if result.returncode == 0:
                break
            if result.returncode not in (3, 4, 5):
                return result.returncode
            failed |= result.returncode == 4
            if selected and result.returncode != 5:
                break
        return 1 if failed else 0


def check_package():
    """Exercise actual packaged dependencies and synthetic manifests. No service calls."""
    import coder_maintenance
    import experiment_cloud
    import student_mounts
    import student_bootstrap
    import worker_package as package
    from experiment_dav import exchange_ctl, LAYOUT, dav_artifact

    example = '00000000-0000-4000-8000-000000000001'
    disk = disks.Experiment(example, '1' * 32, 'a' * 64, 31011, 1, Path('unused'))
    for stage in (True, False):
        disk.roles(bootstrap=stage)
    check(
        student_bootstrap.contract.pending_pvc(student_bootstrap.pending(disk), True)['metadata'][
            'namespace'
        ]
        == disk.ns
    )
    check(list(training.scope.objects(example))[-1]['kind'] == 'RoleBinding')
    check(callable(experiment_cloud.external.verify_mount) and callable(student_mounts.publish))
    check(dav_artifact.packaged(disk.ns, LAYOUT, 'r79-dav').digest == LAYOUT['digest'])
    check(projects.bundle(disk.ns).digest == projects.LAYOUT['digest'])
    for module in (coder_maintenance, training.scope, exchange_ctl, package, identity, disks):
        check(Path(module.__file__).resolve().is_relative_to(ROOT))
    package.check_plan(ROOT, exchange_ctl)


def check_components():
    from student_access import SECRET, validate
    from student_control import get

    from experiment_dav import checked_controller

    validate(get('secret', SECRET, 'lab-policy'))
    checked_controller()
    if ROOT != CONTROL:
        check_package()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--once', action='store_true', help='reconcile pending student requests')
    modes.add_argument('--next', action='store_true', help=argparse.SUPPRESS)
    modes.add_argument('--offline', action='store_true', help='test a packaged worker with synthetic IDs')
    modes.add_argument('--check', action='store_true', help='read-only reachability and roster counts')
    parser.add_argument('--case', help='specific Policy request UUID, never a login name')
    args = parser.parse_args()
    if args.offline:
        check(ROOT != CONTROL and not args.case)
        check_package()
        print('PASS packaged operator, training, bootstrap and both DAV layouts')
        return 0
    context()
    if args.check:
        check_components()
        directory = identity.Directory()
        check(directory.call('GET', '/groups?max=1000'), 'permission')
        ids = identity.links()
        cloud.operator(ids)
        print('PASS read-only directory, Coder links', len(ids))
        return 0
    return one(args.case) if args.next else drain(args.case)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as err:
        trace(err)
        sys.exit(1)

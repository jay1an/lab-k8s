"""Drive one explicit live benchmark case with the existing QA and admin sessions."""

import argparse
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from live_gpu import accept, distributed, evidence
from live_gpu.qwen import analysis, drives
from live_gpu.qwen.campaign import CASES, ROOT, Campaign, Experiment
from policy_summary import read
from qa_dav import require, visit
from release_bundle import k


def check_idle():
    """Before a new campaign or grant, check the whole queue after trial() pins the cluster."""
    idle = read(k, 'SELECT to_json(NOT EXISTS(SELECT FROM training_jobs WHERE finished_at IS NULL));')
    require(idle is True, 'training in progress or queued, postpone the benchmark')


def observe(run, ns, session):
    last = None
    cutoff = time.monotonic() + 700
    while time.monotonic() < cutoff:
        job = accept.get(session, '/training/jobs/' + run.data['task'])
        require(job['id'] == run.data['task'] and job['spec'] == run.spec(), 'unrecognized training plan')
        status = job['status']
        if status != last:
            print(datetime.now().isoformat(timespec='seconds'), status, job.get('reason'))
            last = status
        if status == 'queued' and 'waiting' not in run.data:
            # Do not slow dispatch to force a sample. Inspect this evidence
            # only after the task is closed and the QA quota is restored.
            fields = ('created_at', 'queued_at', 'queue_expires_at', 'approval_expires_at')
            waiting = {key: job.get(key) for key in fields}
            waiting.update(deadline=bool(job.get('deadline')), placement=bool(job.get('placement')))
            run.save(waiting=waiting)
        if status in accept.FREE:
            return job
        if status == 'running':
            if run.cards == 4 and 'hosts' not in run.data:
                distributed.sample(run, ns, job, run.grant(session))
            if run.cards != 4 and 'pod_node' not in run.data:
                evidence.sample(run, ns, job, run.grant(session))
            if run.mode == 'interrupt' and 'hosts' in run.data and 'cancelled' not in run.data:
                marker = re.search(r'CHECKPOINT DURABLE (\d+) ([0-9a-f]{64})', job.get('log_tail', ''))
                if marker:
                    require(int(marker[1]) == run.steps // 2, 'unexpected checkpoint boundary')
                    run.save(checkpoint=marker[2])
                    distributed.cancel_task(run, session)
        time.sleep(1)
    raise RuntimeError('observe deadline exceeded, check this trial before resuming')


def inspect(run, job, session):
    cancelled = run.mode == 'interrupt'
    require(job['status'] == ('cancelled' if cancelled else 'succeeded'), 'job did not finish as expected')
    require(('hosts' if run.cards == 4 else 'pod_node') in run.data, 'live placement not confirmed')
    grant = run.grant(session)
    require(
        grant['uses_consumed'] == 1
        and grant['state'] in ('EXHAUSTED', 'EXPIRED')
        and not grant.get('run_deadline'),
        'grant not closed',
    )
    require(
        not any(key in job for key in ('queue_expires_at', 'approval_expires_at', 'queue_shortfall')),
        'stale queue information after completion',
    )
    if 'waiting' in run.data:
        analysis.verify_queue(run.data['waiting'], grant)
        print('PASS observed queue and approval deadlines, no early placement')
    if run.cards == 4:
        distributed.ledger(run, session, cancelled)
    else:
        accept.verify_simulation(session, run)
    elapsed = datetime.fromisoformat(job['finished_at']) - datetime.fromisoformat(job['created_at'])
    run.save(
        submitted=job['created_at'],
        finished=job['finished_at'],
        seconds=elapsed.total_seconds(),
        dispatched=grant['dispatched_at'],
    )
    report = drives.download(run, run.files, run.folder)
    require(
        report['contract']['world'] == run.cards
        and report['mode'] == run.mode
        and report['contract']['files'] == run.suite.data['files'],
        'report mismatch',
    )
    if run.native:
        expected = run.native
        checkpoint = job.get('checkpoint') or {}
        require(
            checkpoint == dict(path='outputs/checkpoint.safetensors', bytes=expected['bytes'],
                               sha256=expected['digest'])
            and report['parent'] == expected['parent']
            and report['checkpoint_sha'] == expected['digest']
            and 'Restored all ranks, next step 49' in job['log_tail'],
            'missing immutable portal checkpoint or step',
        )
        print('PASS native history selection, exact SHA, original project and read-only checkpoint on all ranks')
    if cancelled:
        require(
            job.get('reason') == 'user_cancelled'
            and run.data['cancelled']
            and run.data['outputs']['checkpoint.safetensors']
            == report['checkpoint']
            == run.data['checkpoint'],
            'cancellation or checkpoint was not durable',
        )
        print('PASS cancelled after a committed state on both hosts')
    else:
        require(
            job['exit_code'] == 0
            and 'PASS Qwen LoRA' in job['log_tail']
            and report['export'] == run.data['outputs']['adapter_model.safetensors'],
            'missing adapter or exit',
        )
        print('validation', report.get('before'), 'to', report['after'])
    for part in report['segments']:
        print(
            part['start'],
            part['stop'],
            'steps, samples/s',
            round(part['stats']['examples_per_second'], 2),
            'PyTorch allocated peak MiB',
            [round(r['allocated'] / 2**20) for r in part['ranks']],
        )
    print('PASS real project and readback', run.case, 'submission through retirement', run.data['seconds'])
    run.browser(session, 'verify')
    run.save(verified=True)


def drive(suite, run, action, ns, session, files):
    run.files = files
    require(suite.data.get('ready') and not suite.data.get('removed'), 'no active campaign')
    require(accept.get(session, '/me/gpu-credits').get('simulated') is True, 'expected simulated GPU credits')
    if action == 'prepare':
        require('request' not in run.data, 'cannot edit a submitted project')
        accept.baseline(session, ns, run.cards)
        run.prepare(files)
        print('PASS prepared', run.case)
        return
    require(run.data.get('ready'), 'not staged')
    if action == 'start':
        require('request' not in run.data, 'use continue to follow an existing request')
    if action in ('start', 'continue') and 'task' not in run.data:
        pending = None
        if action == 'continue':
            row = run.find_request(session)
            if row and row['status'] == 'PENDING':
                pending = row['id']
            elif row and row['status'] == 'APPROVED':
                require(row.get('decision', {}).get('reason') == run.reason, 'not this trial')
                run.save(grant=accept.identifier(row['grant_id']))
        accept.baseline(session, ns, run.cards, allowed=run.data.get('grant'), pending=pending)
        with distributed.budget(run, ns, session, False):
            if 'request' not in run.data:
                run.browser(session, 'choose')
                print('PASS real input, script and command in browser')
            run.approve(session, ns)
            run.submit(session, ns)
            job = observe(run, ns, session)
    else:
        require('task' in run.data, 'no submitted task')
        if action == 'verify':
            job = accept.get(session, '/training/jobs/' + run.data['task'])
            require(job['status'] in accept.FREE and job['spec'] == run.spec(), 'not a finished trial')
        else:
            job = observe(run, ns, session)
        distributed.reclaimed(run, ns, session)
    accept.baseline(session, ns)
    inspect(run, job, session)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        'action',
        choices=[
            'stage',
            'prepare',
            'start',
            'continue',
            'verify',
            'restore',
            'handoff',
            'link',
            'ack-empty',
            'audit',
            'cleanup',
            'removed',
        ],
    )
    parser.add_argument('case', choices=CASES, nargs='?')
    parser.add_argument('--sequence', type=int, choices=range(1, 10), default=1)
    parser.add_argument('--attempt', type=int, choices=range(1, 10), default=1)
    parser.add_argument(
        '--reviewed-log-sha256', help='ack-empty only, digest of the reviewed failed job log tail'
    )
    args = parser.parse_args()
    if args.action != 'ack-empty' and args.reviewed_log_sha256:
        parser.error('log acknowledgement only applies to ack-empty')
    single = args.action not in ('stage', 'audit', 'cleanup', 'removed')
    if single != bool(args.case) or (args.action in ('handoff', 'link') and args.case != 'interrupt'):
        parser.error('use a case for individual tasks, link or handoff only for interrupt')
    limits = accept.LIMITS
    if args.action == 'restore':
        n = CASES[args.case]
        limits = dict(limits, cpu_millicores=n * 1000, memory_bytes=n * 6 << 30)
    with accept.trial(limits=limits) as (actor, ns, session):
        if args.action in ('stage', 'start'):
            check_idle()
        suite = Campaign(args.sequence, create=args.action == 'stage')
        if args.action not in ('restore', 'audit', 'cleanup', 'removed'):
            require(not suite.data.get('retiring'), 'campaign retirement has begun')
        if not single:
            accept.baseline(session, ns)
            if args.action == 'stage':
                require(not suite.data.get('removed'), 'retired suite')
                visit(actor, accept.auth.cloud, lambda files: drives.stage(suite, files, session, ROOT))
            else:
                from live_gpu.qwen.cleanup import retire

                visit(actor, accept.auth.cloud, lambda files: retire(suite, files, session, args.action))
                accept.baseline(session, ns)
            return
        run = Experiment(suite, args.case, args.attempt, create=args.action == 'prepare')
        if args.action == 'restore':
            with distributed.budget(run, ns, session, True):
                pass
            accept.baseline(session, ns)
        elif args.action == 'ack-empty':
            from live_gpu.qwen.cleanup import acknowledge

            accept.baseline(session, ns)
            visit(
                actor,
                accept.auth.cloud,
                lambda files: acknowledge(run, files, session, args.reviewed_log_sha256),
            )
        elif args.action == 'link':
            accept.baseline(session, ns)
            job = accept.get(session, '/training/jobs/' + run.data['task'])
            require(job['status'] == 'cancelled' and job['spec'] == run.spec() and job.get('can_resume')
                    and run.data.get('verified') and run.data.get('cancelled')
                    and not suite.data.get('resume') and not suite.data.get('removed'),
                    'no suitable native parent')
            source = run.folder / 'checkpoint.safetensors'
            require(drives.digest(source) == run.data['checkpoint'], 'unverified checkpoint')
            native = dict(name=run.name, parent=job['id'], digest=run.data['checkpoint'],
                          bytes=source.stat().st_size, project=run.data['project'])
            require(suite.data.get('native', native) == native, 'different native parent')
            suite.save(native=native)
            print('PASS linked historical task only. No new project or checkpoint copy.')
        elif args.action == 'handoff':
            require(not suite.data.get('native'), 'this trial uses native resume')
            accept.baseline(session, ns)
            require(
                run.data.get('verified') and run.data['cancelled'] and not suite.data.get('removed'),
                'unverified checkpoint',
            )
            source = run.folder / 'checkpoint.safetensors'
            path = drives.EXCHANGE + '/' + suite.name + '/resume.safetensors'
            visit(
                actor,
                accept.auth.cloud,
                lambda files: drives.put_checked(files, path, source, run.data['checkpoint']),
            )
            suite.save(resume=run.data['checkpoint'])
        else:
            visit(actor, accept.auth.cloud, lambda files: drive(suite, run, args.action, ns, session, files))


if __name__ == '__main__':
    main()

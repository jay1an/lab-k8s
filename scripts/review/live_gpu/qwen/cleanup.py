"""Remove only the QA campaign's verified source, input and result copies."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import re

from live_gpu import accept
from live_gpu.qwen import analysis, drives
from live_gpu.qwen.campaign import CASES, Experiment
from live_gpu.owner_manifest import remove_verified
from qa_dav import PROJECTS, RESULTS, require


def failure_receipt(run, job):
    require(
        job['id'] == run.data['task']
        and job['spec'] == run.spec()
        and job['status'] == 'failed'
        and job.get('reason') == 'script_error'
        and job.get('exit_code')
        and job.get('log_tail')
        and not run.data.get('outputs'),
        'not an empty failed script',
    )
    return hashlib.sha256(job['log_tail'].encode()).hexdigest()


def acknowledge(run, files, session, expected):
    """Only a reviewed log digest and an empty result folder may be acknowledged."""
    task = run.data['task']
    job = accept.get(session, '/training/jobs/' + task)
    actual = failure_receipt(run, job)
    require(expected == actual, 'inspect this failed script before acknowledging log SHA-256 ' + actual)
    require(not files.names(RESULTS + '/' + task + '/outputs'), 'preserve unexpected artifacts')
    run.save(empty_failure=actual)
    print('PASS acknowledged reviewed failure with no artifacts')


def settle(run, outcome, grant, session, periods):
    month = (
        datetime.fromisoformat(grant['dispatched_at'])
        .astimezone(timezone(timedelta(hours=8)))
        .strftime('%Y-%m')
    )
    if month not in periods:
        _, rows = accept.statement(lambda path: accept.get(session, path), None, month)
        periods[month] = {r['id']: r for r in rows if r['source'] == 'training'}
    row = periods[month][run.data['task']]
    seconds = row['card_seconds']
    require(
        row['state'] == 'closed'
        and not row['review']
        and row['outcome'] == outcome
        and row['cards'] == run.cards
        and row['gpu_type_id'] == 'tesla-t4-16gb'
        and row['points_per_hour'] == 1
        and row['max_seconds'] == 300
        and row['held_point_seconds'] == row['waived_point_seconds'] == 0
        and 0 < seconds == row['used_point_seconds'] <= 300 * run.cards
        and row['returned_point_seconds'] == 300 * run.cards - seconds,
        'incomplete simulated settlement',
    )
    run.save(card_seconds=seconds)


def manifest(suite, session):
    periods = {}
    inputs = dict(suite.data['files'])
    if suite.data.get('resume'):
        inputs['resume.safetensors'] = suite.data['resume']
    trees = dict(projects={}, LabRuns={}, exchange={suite.name: inputs})
    for path in sorted(accept.OUTPUT.glob(suite.name + '-*.json')):
        receipt = json.loads(path.read_text())
        case = receipt['case']
        require(
            case in CASES and re.fullmatch(suite.name + '-' + case + '-[1-9]', path.stem),
            'invalid project receipt',
        )
        run = Experiment(suite, case, int(path.stem[-1]))
        source = run.data['project']
        core = {'src/' + n + '.py' for n in ('fit', 'checkpoint', 'learning', 'measure', 'runtime')}
        project_files = core | {'plan.json', 'wheels.json'}
        require(set(source) in (project_files, project_files | {'src/schedule.py'}), 'unexpected QA source')
        project = {
            'src': {name[4:]: v for name, v in source.items() if name.startswith('src/')},
            'plan.json': source['plan.json'],
            'wheels.json': source['wheels.json'],
        }
        trees['projects'][run.name] = project
        if 'task' not in run.data:
            require('grant' not in run.data and 'request' not in run.data, 'unfinished application')
            continue
        task = run.data['task']
        job = accept.get(session, '/training/jobs/' + task)
        grant = run.grant(session)
        require(
            job['spec'] == run.spec()
            and job['id'] == task
            and job['status'] in accept.FREE
            and grant['state'] in ('EXPIRED', 'EXHAUSTED')
            and grant['uses_consumed'] == 1
            and not grant.get('run_deadline'),
            'unverified job',
        )
        if run.data.get('verified'):
            outcome = 'cancelled' if run.mode == 'interrupt' else 'completed'
            require(
                job['status'] == ('cancelled' if run.mode == 'interrupt' else 'succeeded'), 'status mismatch'
            )
            analysis.read(run)
            outputs = run.data['outputs']
        else:
            # Preserve incomplete/surprising results for investigation.
            require(run.data.get('empty_failure') == failure_receipt(run, job), 'unreviewed failed run')
            outcome = 'script_error'
            outputs = {}
        settle(run, outcome, grant, session, periods)
        shape = {'project': dict(project, outputs=outputs), 'console.log': 'log'}
        if run.cards == 4:
            shape['console-peer.log'] = 'log'
        trees['LabRuns'][task] = shape
    require(trees['projects'] and trees['LabRuns'], 'empty campaign')
    return trees


def retire(suite, files, session, action):
    trees = manifest(suite, session)
    if action == 'audit':
        print('PASS verified', len(trees['LabRuns']), 'jobs and closed simulated receipts, no deletion')
        return
    if action == 'cleanup' and not suite.data.get('retired'):
        again = suite.data.get('retiring', False)
        suite.save(retiring=True)
        remove_verified(trees, again=again)
        suite.save(retired=True)
    require(suite.data.get('retired'), 'no retirement receipt')
    for drive, group in [(PROJECTS, 'projects'), (RESULTS, 'LabRuns'), (drives.EXCHANGE, 'exchange')]:
        require(not (files.names(drive) & trees[group].keys()), 'unrefreshed directory')
        for name in trees[group]:
            require(not files.exists(drive + '/' + name), 'temporary folder still visible')
    suite.save(removed=True)
    print('PASS retired suite. No remaining project, result, or input directories.')

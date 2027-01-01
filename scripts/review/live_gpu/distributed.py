"""Live, single-use dual-host exercise for the designated acceptance identity.

The only account change is a reversible CPU and memory increase via the
normal administrator API. Never change a GPU allowance, disk or workspace.
"""

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import sys
import time
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from live_gpu.accept import (
    FREE, LIMITS, OUTPUT, QA, Run, auth, baseline, check_weights, get, identity,
    require, statement, trial,
)
from policy_summary import read
from release_bundle import k
from verification_accounts import select

PAIR_LIMITS = dict(LIMITS, cpu_millicores=2000, memory_bytes=4 << 30)


class PairTrial(Run):
    limits = PAIR_LIMITS
    loss_ratio = 0.001

    def spec(self):
        return dict(super().spec(), node_count=2, cpu=2, memory_gib=4)


def edit_limits(manager, run, before, after, cycle, revision=None):
    url = '/admin/users/' + QA
    current = get(manager, url)
    require(current['subject']['coder_user_id'] == QA and current['limits'] == before,
            'unexpected QA budget')
    require(not any(current['usage'].values()) and not any(current['reserved'].values()),
            'QA budget is still occupied')
    actual = current['settings_revision']
    require(actual and (revision is None or revision == actual), 'QA settings changed during trial')
    patch = dict(expected_revision=actual, reason=run.reason,
                 limits={key: after[key] for key in ('cpu_millicores', 'memory_bytes')})
    response = manager.patch(auth.base + auth.platform + url + '/settings', json=patch, timeout=20,
                             headers={'Idempotency-Key': run.key(f'limits {cycle} {actual}')},
                             allow_redirects=False)
    require(response.status_code == 200, 'QA allowance edit HTTP ' + str(response.status_code))
    updated = response.json()
    require(updated['limits'] == after and updated['settings_revision'] != actual,
            'QA budget change not confirmed')
    return updated['settings_revision']


def resources(namespace, name, task):
    return auth.get(name, '-n', namespace, '-l', 'lab.example/training-id=' + task)['items']


def reclaimed(run, namespace, session):
    task = run.data.get('task')
    if not task:
        return
    for _ in range(90):
        job = get(session, '/training/jobs/' + task)
        require(job['spec'] == run.spec(), 'unexpected cleanup subject')
        if job['status'] in FREE and not any(
            resources(namespace, kind, task) for kind in ('jobs', 'pods', 'networkpolicies')
        ):
            print('PASS both Jobs, Pods and peer policy absent')
            return
        time.sleep(1)
    raise RuntimeError('training cleanup still pending')


def projected(namespace):
    return auth.get('resourcequota', 'lab-runtime-budget', '-n', namespace)['spec']['hard']


def wait_projection(namespace, original):
    for _ in range(60):
        if projected(namespace) == original:
            print('PASS original namespace quota including GPU, CPU, memory and Pod limits')
            return
        time.sleep(1)
    raise RuntimeError('original QA quota has not propagated yet')


@contextmanager
def budget(run, namespace, session, recovery):
    """Only undo our own temporary change. Preserve old receipts on a resume."""
    with auth.login(select('admin', auth)) as manager:
        cycles = sum(key.startswith('raised_') for key in run.data)
        if recovery:
            revision = run.data[f'raised_{cycles}'] if cycles else run.data['raised']
        else:
            if 'original' not in run.data:
                previous = projected(namespace)
                require(previous.get('requests.nvidia.com/gpu') == '0', 'unexpected starting quota')
                run.save(original=previous)
            # A restored account can have the same settings revision. Scope
            # operation IDs to this cycle so a retry cannot replay an old edit.
            cycles += 1
            revision = edit_limits(manager, run, LIMITS, run.limits, cycles)
        try:
            if not recovery:
                run.save(**{f'raised_{cycles}': revision})
            identity(session, run.limits)
            yield
        finally:
            reclaimed(run, namespace, session)
            edit_limits(manager, run, run.limits, LIMITS, cycles, revision)
            me = identity(session)
            print('PASS original QA quota and stopped workspace restored')
            if 'original' in run.data and not any(
                    g['state'] in ('SCHEDULED', 'IN_USE', 'ACTIVE') for g in me['grants']):
                wait_projection(namespace, run.data['original'])


def sample(run, namespace, job, grant):
    placement = job['placement']
    expected = {placement['node'], placement['peer']['node']}
    require(placement['confirmed'] and placement['peer']['confirmed'] and
            expected == {'lab-t4-01', 'lab-t4-02'}, 'unexpected pair')
    pods = resources(namespace, 'pods', job['id'])
    if len(pods) != 2 or any(pod['status']['phase'] != 'Running' for pod in pods):
        return False
    observed = set()
    memory = str(job['spec']['memory_gib'] // 2) + 'Gi'
    for pod in pods:
        labels = pod['metadata']['labels']
        require(labels['lab.example/owner-id'] == QA and labels['lab.example/managed-by'] == 'lab-runtime'
                and labels['lab.example/training-phase'] == 'train', 'unverified training Pod')
        observed.add(pod['spec']['nodeName'])
        (container,) = pod['spec']['containers']
        for key in ('limits', 'requests'):
            values = container['resources'][key]
            require(int(values['nvidia.com/gpu']) == 2 and values['memory'] == memory and
                    values['cpu'] == str(job['spec']['cpu'] // 2), 'unexpected split')
    require(expected == observed and tuple(grant[k] for k in ('uses_consumed', 'state')) == (1, 'IN_USE'),
            'expected a single dispatch on two distinct hosts')
    start, end = (datetime.fromisoformat(grant[k]) for k in ('dispatched_at', 'run_deadline'))
    require((end - start).total_seconds() == 300, 'training deadline changed')
    (rule,) = resources(namespace, 'networkpolicies', job['id'])
    labels = rule['spec']['podSelector']['matchLabels']
    require(labels['lab.example/training-id'] == job['id'] and labels['lab.example/owner-id'] == QA,
            'unexpected network scope')
    run.save(hosts=sorted(observed))
    print('PASS two running Pods, each 2 GPUs,', job['spec']['cpu'] // 2, 'vCPU,', memory, 'and one group network policy')
    return True


def cancel_task(run, session):
    path = auth.platform + '/training/jobs/' + run.data['task'] + '/cancel'
    session.headers['Idempotency-Key'] = run.key('cancel')
    try:
        auth.api(session, path, {})
    finally:
        session.headers.pop('Idempotency-Key', None)
    run.save(cancelled=True)
    print('PASS cancellation accepted')


def check_resume_source(run, session, job):
    resume = job['spec'].get('resume')
    if not resume:
        return
    done = bool(job.get('finished_at'))
    if not done and run.data.get('source_protected'):
        return
    source = get(session, '/training/jobs/' + resume['job_id'])
    require(source['id'] == resume['job_id'] and source['finished_at'], 'wrong source task')
    if done:
        require(source.get('file_state') != 'in_use', 'source still marked in use after reclamation')
        print('PASS source file action restored after continuation')
    elif source.get('file_state') == 'in_use':
        run.save(source_protected=True)
        print('PASS original directory protected during continuation')
    else:
        # Status can change between the two GETs. Only a completed child
        # can legitimately have released its source during that interval.
        require(get(session, '/training/jobs/' + job['id']).get('finished_at'),
                'active continuation did not protect its source')


def observe(run, namespace, session, cancel, *, planned_failure=False):
    previous = None
    end = time.monotonic() + 420
    while time.monotonic() < end:
        job = get(session, '/training/jobs/' + run.data['task'])
        require(job['id'] == run.data['task'] and job['spec'] == run.spec(), 'different task')
        check_resume_source(run, session, job)
        grant = run.grant(session)
        status = (job['status'], grant['state'], grant['uses_consumed'], job.get('reason'))
        if status != previous:
            print('Task, grant, uses, reason', *status)
            previous = status
        if job.get('finished_at'):
            break
        if job['status'] == 'running' and 'hosts' not in run.data:
            sample(run, namespace, job, grant)
        if cancel and 'hosts' in run.data and 'cancelled' not in run.data:
            cancel_task(run, session)
        time.sleep(0.8)
    expected = 'cancelled' if cancel else 'failed' if planned_failure else 'succeeded'
    require(job['status'] == expected, 'unexpected final status')
    require('hosts' in run.data and grant['state'] in ('EXHAUSTED', 'EXPIRED') and
            grant['uses_consumed'] == 1 and not grant.get('run_deadline'), 'missing dispatch or grant close')
    if planned_failure:
        require(job['reason'] == 'script_error' and job['exit_code'] != 0
                and 'QA planned worker exit' in job['log_tail'], 'unexpected failure source')
    elif not cancel:
        log = job['log_tail']
        require(job['exit_code'] == 0 and all(f'进程 {rank}/4' in log for rank in range(1, 5))
                and all(f'[{name}]' in log for name in run.data['hosts']), 'missing ranks')
        first, last = ('21', '40') if job['spec'].get('resume') else ('1', '20')
        loss = dict(re.findall(r'epoch (\d+)/' + last + r'\s+loss=([\d.]+)', log))
        require(float(loss[last]) < run.loss_ratio * float(loss[first]), 'insufficient convergence')
        print('PASS four distinct ranks, loss', loss[first], 'to', loss[last])
    return job


def ledger(run, session, cancel, *, planned_failure=False):
    started = datetime.fromisoformat(run.grant(session)['dispatched_at'])
    month = started.astimezone(timezone(timedelta(hours=8))).strftime('%Y-%m')
    _, lines = statement(lambda path: get(session, path), None, month)
    task = UUID(run.data['task'])
    (item,) = [line for line in lines if line['source'] == 'training' and line['id'] == str(task)]
    expected = 'cancelled' if cancel else 'script_error' if planned_failure else 'completed'
    require(item['state'] == 'closed' and not item['review'] and
            item.get('outcome') == expected and
            item['cards'] == 4 and item['gpu_type_id'] == 'tesla-t4-16gb' and
            item['points_per_hour'] == 1 and item['max_seconds'] == 300,
            'unexpected distributed receipt')
    if planned_failure:
        # The leader must be confirmed in the same transaction as the
        # worker exit. Never substitute cleanup time for a missing end.
        bound = read(k, f"""
            SELECT to_json(count(*)=2 AND
                count(*) FILTER (WHERE s.node_rank=0 AND s.ended_at IS NULL
                    AND s.confirmed_at=r.closed_at)=1 AND
                count(*) FILTER (WHERE s.node_rank=1 AND s.ended_at IS NOT NULL)=1)
            FROM gpu_credit_runs r JOIN gpu_credit_spans s USING(source,run_id)
            WHERE r.source='training' AND r.owner_id='{QA}' AND r.run_id='{task}'
              AND r.cards=4 AND r.node_count=2 AND r.outcome='script_error';
        """)
        require(bound is True, 'expected one live peer with a confirmed cutoff and one actual termination')
        print('PASS one terminal worker and a verified running peer at settlement')
    # This fixed two-host example has no retries. Compare the one public
    # receipt to two independent, bounded process intervals, not wall time.
    endpoint = 'coalesce(s.ended_at, s.confirmed_at)' if planned_failure else 's.ended_at'
    samples = read(k, f"""
        SELECT json_agg(json_build_array(s.node_rank,
            floor(extract(epoch FROM least(r.closed_at, {endpoint}) -
                    greatest(r.opened_at, s.started_at)))::int) ORDER BY s.node_rank)
        FROM gpu_credit_runs r JOIN gpu_credit_spans s USING(source,run_id)
        WHERE r.source='training' AND r.owner_id='{QA}' AND r.run_id='{task}'
          AND r.cards=4 AND r.node_count=2 AND r.closed_at IS NOT NULL;
    """)
    require(samples and [rank for rank, _ in samples] == [0, 1] and
            all(0 <= seconds <= 300 for _, seconds in samples), 'missing interval')
    used = sum(seconds * 2 for _, seconds in samples)
    require(0 < used <= 1200 and item['card_seconds'] == item['used_point_seconds'] == used
            and item['held_point_seconds'] == item['waived_point_seconds'] == 0
            and item['returned_point_seconds'] == 1200 - used, 'simulated GPU mismatch')
    print('PASS two measured host durations', [sec for _, sec in samples],
          'one receipt, simulated card seconds', used, 'unused released', 1200 - used)


def verify_streams(job):
    placement = job['placement']
    logs = job['node_logs']
    require([x['node'] for x in logs] == [placement['node'], placement['peer']['node']],
            'wrong node streams')
    for i, item in enumerate(logs):
        ranks = sorted(map(int, re.findall(r'进程 (\d+)/4', item['log_tail'])))
        require(ranks == [2*i + 1, 2*i + 2], 'missing or misattributed ranks')
    print('PASS node logs identify exactly the two local ranks on each host')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'start', 'resume', 'verify', 'restore'))
    parser.add_argument('--cancel', action='store_true', help='cancel a second trial after both Pods start')
    parser.add_argument('--attempt', type=int, choices=range(1, 10), default=1)
    args = parser.parse_args()
    restore = args.action == 'restore'
    limits = PAIR_LIMITS if restore else LIMITS
    case = 'cancel' if args.cancel else 'finish'
    with trial(limits=limits) as (actor, namespace, session):
        run = PairTrial(OUTPUT / f'pair-{case}-{args.attempt}.json', 4)
        require(get(session, '/me/gpu-credits').get('simulated') is True, 'not in simulation mode')
        if args.action in ('start', 'check'):
            baseline(session, namespace, 4)
            run.browser(session, 'minimum')
            print('PASS original QA budget cannot request an unusable four-card run')
            if args.action == 'check':
                return
            require(not run.data, 'trial already registered')
            run.save(run=str(uuid4()), owner=QA, cards=4)
        require(run.data, 'missing checkpoint')
        if args.action == 'verify' or (args.action == 'resume' and 'task' in run.data):
            reclaimed(run, namespace, session)
            job = observe(run, namespace, session, args.cancel)
        else:
            with budget(run, namespace, session, restore):
                if args.action == 'restore':
                    return
                run.approve(session, namespace)
                run.submit(session, namespace)
                job = observe(run, namespace, session, args.cancel)
        baseline(session, namespace)
        ledger(run, session, args.cancel)
        if not args.cancel:
            verify_streams(job)
            check_weights(run, job, actor, auth.cloud)
            run.browser(session, 'verify')
        print('PASS distributed', case, 'and single-use authorization with original quota')


if __name__ == '__main__':
    main()

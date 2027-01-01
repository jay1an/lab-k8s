"""Bounded, resumable live example for the designated QA identity only.

No K8s mutations, quota edits, workspace starts or local uploads. A single
approval lasts at most 15 minutes before dispatch, then 5 minutes at most.
"""

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import UUID, uuid4, uuid5

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(HERE.parent), str(ROOT / 'scripts/operations')]
import exchange_pilot as auth

from qa_dav import QA
from live_gpu.evidence import check_weights, observe
from gpu_credit_report import statement

LIMITS = dict(
    cpu_millicores=1000,
    memory_bytes=2 << 30,
    gpu_standard=0,
    gpu_premium=0,
    max_workspaces=1,
    scratch_bytes=0,
    home_bytes=10 << 30,
)
FREE = ('succeeded', 'failed', 'cancelled', 'timed_out')
OUTPUT = ROOT / 'target/live-gpu'
require = auth.require


def identifier(value):
    require(isinstance(value, str) and str(UUID(value)) == value, 'invalid checkpoint identifier')
    return value


def get(session, path):
    return auth.api(session, auth.platform + path)


def identity(session, limits=LIMITS):
    me = get(session, '/me')
    require(
        me['subject']['coder_user_id'] == QA
        and not me['subject']['is_admin']
        and me['subject']['status'] == 'active'
        and me['usage']['limits'] == limits
        and me['home']['status'] == 'READY',
        'QA quota or identity changed',
    )
    require(
        [i['status'] for i in get(session, '/workspaces')['items']] == ['stopped'],
        'QA workspace must remain stopped',
    )
    return me


def baseline(session, namespace, cards=0, allowed=None, *, limits=LIMITS, pending=None):
    me = identity(session, limits)
    for kind in ('usage', 'reserved'):
        require(not any(me['usage'][kind].values()), 'QA still has resource usage')
    active = {g['id'] for g in me['grants'] if g['state'] in ('SCHEDULED', 'IN_USE', 'ACTIVE')}
    require(active == ({allowed} if allowed else set()), 'unexpected grant')
    access = get(session, '/me/gpu-authorizations')
    require(
        all(
            r['state'] in ('REVOKED', 'EXPIRED', 'EXHAUSTED') and r['grant_id'] != allowed
            for r in access['items']
        )
        and all(
            p['effective_limit_cards'] == 0 and p['remaining_cards'] == 0 for p in access['pools'].values()
        ),
        'workspace GPU permissions changed',
    )
    requests = get(session, '/requests?status=PENDING&limit=10')['items']
    require([row['id'] for row in requests] == ([identifier(pending)] if pending else []),
            'another pending request')
    require(
        all(job['status'] in FREE for job in get(session, '/training/jobs')['items']), 'another live job'
    )
    for resource in ['jobs', 'pods']:
        require(
            not auth.get(resource, '-n', namespace, '-l', 'app=lab-training')['items'],
            'existing training resources',
        )
    require(get(session, '/me/storage-access')['projects'], 'missing Cloud results folder')
    caps = get(session, '/training/capabilities')
    require(caps['enabled'] and 'linear' in caps['examples'], 'example not available')
    (gpu,) = [
        p
        for p in caps['profiles']
        if p['gpu_type_id'] == 'tesla-t4-16gb' and p['environment'] == 'pytorch-2.7.1-cu128'
    ]
    if cards == 4:
        require(
            gpu['available'] >= cards and any(
                p['cards'] == cards and any(s['cpu'] >= 2 and s['memory_gib'] >= 4 for s in p['slots'])
                for p in gpu.get('pairs', [])
            ),
            'certified pair unavailable',
        )
    elif cards:
        require(gpu['max_free_on_node'] >= cards and gpu['available'] >= cards, 'T4s unavailable')
    print(
        'PASS expected quota, workspace stopped, grants and tasks accounted for, T4 available',
        gpu['available'],
    )


class Run:
    limits = LIMITS

    def __init__(self, path, cards):
        self.path = path
        self.cards = cards
        require(not path.is_symlink(), 'unexpected checkpoint')
        self.data = json.loads(path.read_text()) if path.exists() else {}
        if self.data:
            require(self.data['owner'] == QA and self.data['cards'] == cards, 'wrong checkpoint')
            identifier(self.data['run'])
            for name in ('request', 'grant', 'task'):
                if name in self.data:
                    identifier(self.data[name])

    def save(self, **changes):
        for name, value in changes.items():
            require(self.data.get(name, value) == value, 'checkpoint conflict for ' + name)
        self.data.update(changes)
        with tempfile.NamedTemporaryFile(mode='w', dir=self.path.parent, delete=False) as fp:
            json.dump(self.data, fp)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(fp.name, self.path)

    def key(self, stage):
        return str(uuid5(UUID(self.data['run']), stage))

    @property
    def reason(self):
        return '平台验收 · PyTorch 示例 · ' + self.data['run'][:12]

    def request(self):
        return dict(
            pool='gpu-standard',
            gpu_tier='standard',
            gpu_scope='training',
            gpu_count=self.cards,
            duration_seconds=300,
            reason=self.reason,
        )

    def spec(self):
        dual = self.cards > 1
        return dict(
            project_source='example',
            project='linear',
            args=[],
            minutes=5,
            cpu=1,
            memory_gib=2,
            gpu_count=self.cards,
            launcher='torchrun' if dual else 'python',
            gpu_tier='standard',
            environment='pytorch-2.7.1-cu128',
            script='train_ddp.py' if dual else 'train.py',
            training_grant_id=self.data['grant'],
        )

    def browser(self, session, action, body=None, *, project=None):
        cookies = [
            dict(
                name=c.name,
                value=c.value,
                url=auth.base,
                secure=True,
                httpOnly=c.has_nonstandard_attr('HttpOnly'),
            )
            for c in session.cookies
            if c.domain.lstrip('.') in ('coder.lab.apple1ab.site', 'lab.apple1ab.site')
        ]
        require(cookies, 'no QA browser session')
        options = dict(
            cookies=cookies,
            project=project,
            action=action,
            body=body,
            cards=self.cards,
            owner=QA,
            key=self.key(action) if body else None,
            request=self.data.get('request'),
            task=self.data.get('task'),
        )
        result = subprocess.run(
            ['node', HERE / 'student.cjs'],
            input=json.dumps(options),
            text=True,
            stdout=subprocess.PIPE,
            cwd=ROOT,
            timeout=90,
            check=True,
        ).stdout.strip()
        if body:
            return identifier(result)
        require(result == 'verified', 'browser verification incomplete')

    def find_request(self, session):
        if 'request' not in self.data:
            possible = [
                r for r in get(session, '/requests?limit=25')['items'] if r.get('reason') == self.reason
            ]
            if not possible:
                return None
            (match,) = possible
            self.save(request=identifier(match['id']))
        row = get(session, '/requests/' + self.data['request'])
        require(
            row['id'] == self.data['request']
            and row['subject_id'] == QA
            and row.get('reason') == self.reason
            and row['duration_seconds'] == 300
            and row['pool'] == 'gpu-standard'
            and row.get('gpu_scope') == 'training'
            and row['spec']['gpu_standard'] == self.cards
            and not row.get('workspace_id'),
            'not the expected QA request',
        )
        return row

    def issue_grant(self, manager, request_id, intent):
        manager.headers['Idempotency-Key'] = self.key('approve')
        result = auth.api(manager, auth.platform + '/admin/requests/' + request_id + '/approve', intent)
        require(
            result['request']['id'] == request_id and result['grant']['subject_id'] == QA,
            'approval mismatch',
        )

    def approve(self, session, namespace):
        row = self.find_request(session)
        if row is None:
            baseline(session, namespace, self.cards, limits=self.limits)
            self.save(request=self.browser(session, 'request', self.request()))
            row = self.find_request(session)
            print('PASS student requested a single run in the portal')
        if row['status'] == 'PENDING':
            require('grant' not in self.data, 'grant already recorded')
            if 'start' not in self.data:
                self.save(start=datetime.now(timezone.utc).replace(microsecond=0).isoformat())
            start = datetime.fromisoformat(self.data['start'])
            require(
                timedelta(0) <= datetime.now(timezone.utc) - start < timedelta(minutes=10),
                'old approval window, no new approval',
            )
            (admin,) = [
                a
                for a, roles in auth.cloud['accounts']()
                if a['username'] == 'r8-admin' and 'admin' in roles
            ]
            with auth.login(admin) as manager:
                identity(session, self.limits)
                intent = dict(
                    valid_from=start.isoformat(),
                    valid_until=(start + timedelta(minutes=15)).isoformat(),
                    run_seconds=300,
                    gpu_count=self.cards,
                    reason=self.reason,
                )
                self.issue_grant(manager, row['id'], intent)
            row = self.find_request(session)
        require(
            row['status'] == 'APPROVED' and row.get('decision', {}).get('reason') == self.reason,
            'unrecognized decision',
        )
        self.save(grant=identifier(row['grant_id']))

    def grant(self, session):
        (record,) = [
            g for g in get(session, '/me/grants?limit=25')['items'] if g['id'] == self.data['grant']
        ]
        spec = record['spec']
        require(
            record['subject_id'] == QA
            and record['request_id'] == self.data['request']
            and spec['pool'] == 'gpu-standard'
            and spec['gpu_scope'] == 'training'
            and spec['max_spec']['gpu_standard'] == self.cards
            and spec['max_uses'] == 1
            and record['run_seconds'] == 300,
            'unexpected approval bounds',
        )
        return record

    def submit(self, session, namespace):
        if 'task' not in self.data:
            matches = [
                j
                for j in get(session, '/training/jobs?limit=25')['items']
                if j['spec'].get('training_grant_id') == self.data['grant']
            ]
            if matches:
                (job,) = matches
                require(job['spec'] == self.spec(), 'different job on grant')
                self.save(task=identifier(job['id']))
                return
            grant = self.grant(session)
            require(grant['state'] == 'ACTIVE' and grant['uses_consumed'] == 0, 'no available run')
            baseline(session, namespace, self.cards, self.data['grant'], limits=self.limits)
            self.save(task=self.browser(session, 'submit', self.spec()))
            print('PASS single-use confirmation and exact browser submission')


@contextmanager
def trial(*, limits=LIMITS):
    """Serialize live examples and require the original QA account on this cluster."""
    os.umask(0o077)
    OUTPUT.mkdir(exist_ok=True, mode=0o700)
    require(
        not OUTPUT.is_symlink()
        and OUTPUT.stat().st_uid == os.getuid()
        and not OUTPUT.stat().st_mode & 0o077,
        'private trial directory required',
    )
    with (OUTPUT / 'trial.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        context = subprocess.check_output(['kubectl', 'config', 'current-context'], text=True, timeout=10)
        require(context.strip() == 'kubernetes-admin@lab-gpu-cloud', 'unexpected cluster')
        actor, namespace = auth.pilot()
        require(
            actor['coder_user_id'] == QA
            and actor['username'] == 'r44qaabf396'
            and namespace == 'coder-u-' + QA,
            'wrong account',
        )
        with auth.login(actor) as session:
            identity(session, limits)
            yield actor, namespace, session


def verify_simulation(session, run):
    # Use the dispatch month even if a 5-minute trial crossed midnight
    # into another month. Include all pages to detect duplicate entries.
    dispatched = datetime.fromisoformat(run.grant(session)['dispatched_at'])
    month = dispatched.astimezone(timezone(timedelta(hours=8))).strftime('%Y-%m')
    _, entries = statement(lambda path: get(session, path), None, month)
    matches = [item for item in entries if item['source'] == 'training' and item['id'] == run.data['task']]
    require(len(matches) == 1, 'expected exactly one simulated receipt')
    entry = matches[0]
    require(entry['state'] == 'closed' and entry.get('outcome') == 'completed' and not entry['review'],
            'need to review the training interval')
    require(entry['cards'] == run.cards and entry['gpu_type_id'] == 'tesla-t4-16gb' and
            entry['points_per_hour'] == 1 and entry['max_seconds'] == 300, 'unexpected GPU rate or duration')
    start = datetime.fromisoformat(entry['started_at'])
    end = datetime.fromisoformat(entry['through'])
    seconds = int((end - start).total_seconds())
    require(dispatched <= start < end and 0 < seconds <= 300 and
            entry['card_seconds'] == entry['used_point_seconds'] == seconds * run.cards and
            entry['held_point_seconds'] == entry['waived_point_seconds'] == 0 and
            entry['returned_point_seconds'] == (300 - seconds) * run.cards,
            'GPU simulation does not match elapsed time and reservation')
    print('PASS one simulated receipt, elapsed seconds', seconds, 'cards', run.cards,
          'queue seconds', entry['queue_seconds'], 'released point-seconds', entry['returned_point_seconds'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'start', 'resume', 'verify'])
    parser.add_argument('--cards', type=int, choices=[1, 2], required=True)
    parser.add_argument('--attempt', type=int, choices=range(1, 10), default=1,
                        help='retain earlier receipts when starting a separate regression run')
    parser.add_argument('--credits', action='store_true',
                        help='use separate trial receipts and reconcile the simulated GPU statement')
    args = parser.parse_args()
    with trial() as (actor, namespace, session):
        series = 'credits' if args.credits else 'linear'
        suffix = '' if args.attempt == 1 else f'-{args.attempt}'
        run = Run(OUTPUT / f'{series}-{args.cards}{suffix}.json', args.cards)
        if args.credits:
            require(get(session, '/me/gpu-credits').get('simulated') is True, 'not in simulation mode')
        if args.action == 'check':
            baseline(session, namespace, args.cards)
            run.browser(session, 'check')
            print('PASS example to application, no writes')
            return
        if args.action == 'start':
            require(not run.data, 'existing trial, use resume or verify')
            baseline(session, namespace, args.cards)
            run.save(run=str(uuid4()), owner=QA, cards=args.cards)
        require(run.data, 'no trial to recover')
        if args.action != 'verify':
            run.approve(session, namespace)
            run.submit(session, namespace)
        require('task' in run.data, 'no recorded task')
        job = observe(run, session, namespace)
        baseline(session, namespace)
        check_weights(run, job, actor, auth.cloud)
        run.browser(session, 'verify')
        print('PASS closed grant, training detail links and released resources')
        if args.credits:
            verify_simulation(session, run)


if __name__ == '__main__':
    main()

"""Receipts for a single QA student's bounded, reproducible training campaign."""

import time
from uuid import uuid4

from live_gpu import accept
from live_gpu.qwen import drives
from qa_dav import QA, require

CASES = {
    'one': 1,
    'two': 2,
    'four': 4,
    'interrupt': 4,
    'resume': 4,
    'onebatch': 1,
    'twobatch': 2,
    'bulkone': 1,
    'bulktwo': 2,
    'bulkfour': 4,
}
ROOT = accept.ROOT / 'target' / 'r283'


class Campaign(accept.Run):
    def __init__(self, sequence, *, create=False):
        super().__init__(accept.OUTPUT / f'qwen-suite-{sequence}.json', 4)
        if not self.data:
            require(create, 'stage first')
            self.save(owner=QA, run=str(uuid4()), cards=4)

    @property
    def name(self):
        return 'qwen-data-' + self.data['run'].replace('-', '')[:12]


class Experiment(accept.Run):
    def __init__(self, suite, case, attempt, create=False):
        self.suite = suite
        self.case = case
        self.batch, self.steps = (128, 64) if case.startswith('bulk') else (32, 96)
        self.micro = min(32, self.batch // CASES[case]) if case not in ('one', 'two') else 8
        self.mode = case if case in ('interrupt', 'resume') else 'complete'
        super().__init__(accept.OUTPUT / f'{suite.name}-{case}-{attempt}.json', CASES[case])
        if not self.data:
            require(create, 'prepare this case first')
            self.save(owner=QA, run=str(uuid4()), cards=self.cards, case=case, suite=suite.data['run'])
        require(
            self.data['suite'] == suite.data['run'] and self.data['case'] == case, 'mismatched trial receipt'
        )
        self.limits = dict(accept.LIMITS, cpu_millicores=self.cards * 1000, memory_bytes=self.cards * 6 << 30)

    @property
    def folder(self):
        return ROOT / self.path.stem

    @property
    def native(self):
        return self.suite.data.get('native') if self.mode == 'resume' else None

    @property
    def name(self):
        if self.native:
            return self.native['name']
        return 'qwen-' + self.data['run'].replace('-', '')[:12]

    @property
    def reason(self):
        return '平台验收 · Qwen 微调 · ' + self.case + ' ' + self.data['run'][:12]

    def spec(self):
        body = dict(
            project='projects/' + self.name,
            script='src/fit.py',
            args=['--data', '/input'],
            input=self.suite.name,
            input_source='exchange',
            cpu=self.cards,
            memory_gib=6 * self.cards,
            minutes=5,
            gpu_tier='standard',
            gpu_count=self.cards,
            environment='pytorch-2.7.1-cu128',
            launcher='python' if self.cards == 1 else 'torchrun',
            training_grant_id=self.data['grant'],
        )
        if self.cards == 4:
            body.update(node_count=2)
        if self.native:
            body.update(gpu_type_id='tesla-t4-16gb',
                        resume=dict(job_id=self.native['parent'], argument='--resume'))
        return body

    def issue_grant(self, manager, request_id, intent):
        if self.cards < 4:
            return super().issue_grant(manager, request_id, intent)
        require(self.data['request'] == request_id, 'unexpected approval')
        self.save(grant=self.browser(manager, 'approve', intent))

    def browser(self, session, action, body=None):
        if action not in ('choose', 'submit', 'missing'):
            return super().browser(session, action, body)
        project = dict(
            name=self.name,
            dataName=self.suite.name,
            command='python src/fit.py --data /input',
            cookies=self.files.cookies(),
            distributed=self.cards == 4,
            cards=self.cards,
            cpu=self.cards,
            memory=6 * self.cards,
        )
        return super().browser(
            session, action, body if self.native else (dict(body, requirements=False) if body else None),
            project=dict(project, parent=self.native['parent']) if self.native else project,
        )

    def submissions(self, session):
        jobs = super().submissions(session)
        if not self.native:
            return jobs
        require(self.data.get('missing_verified') is True, 'incomplete negative test')
        return [job for job in jobs if job['id'] != self.data['missing']]

    def check_missing(self, session, namespace):
        """A missing checkpoint must not burn the single approved GPU run."""
        expected = self.spec()
        expected['resume']['path'] = 'outputs/absent.ckpt'
        if 'missing' not in self.data:
            jobs = super().submissions(session)
            if jobs:
                require(len(jobs) == 1 and jobs[0]['spec'] == expected, 'unrelated trial on grant')
                task = jobs[0]['id']
            else:
                accept.baseline(session, namespace, self.cards, self.data['grant'], limits=self.limits)
                task = self.browser(session, 'missing', expected)
            self.save(missing=accept.identifier(task))
        until = time.monotonic() + 350
        while True:
            job = accept.get(session, '/training/jobs/' + self.data['missing'])
            require(job['spec'] == expected and not any(job.get(k) for k in
                    ('placement', 'checkpoint', 'started_at', 'can_resume')), 'unexpected GPU admission')
            if job['status'] in accept.FREE:
                break
            require(time.monotonic() < until, 'CPU rejection not observed')
            time.sleep(1)
        require(job['status'] == 'failed' and job['reason'] == 'checkpoint_missing', 'wrong reason')
        grant = self.grant(session)
        require(grant['state'] == 'ACTIVE' and not grant['uses_consumed']
                and not grant.get('dispatched_at'), 'approval spent on missing checkpoint')
        accept.baseline(session, namespace, self.cards, self.data['grant'], limits=self.limits)
        self.save(missing_verified=True)
        print('PASS missing path rejected in CPU stage. Same grant still unused, no GPU placement.')

    def submit(self, session, namespace):
        if self.native and not self.data.get('missing_verified'):
            self.check_missing(session, namespace)
        super().submit(session, namespace)

    def prepare(self, files):
        if self.native:
            require(not self.suite.data.get('resume') and
                    not files.exists(drives.EXCHANGE + '/' + self.suite.name + '/resume.safetensors'),
                    'unexpected manual handoff')
            self.save(project=self.native['project'], ready=True)
            return
        checkpoint = self.suite.data.get('resume') if self.mode == 'resume' else None
        require(self.mode != 'resume' or checkpoint, 'no verified cancellation checkpoint')
        drives.project(self, self.suite, files, checkpoint)
        self.save(ready=True)

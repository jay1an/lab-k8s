"""Receipts for a single QA student's bounded, reproducible training campaign."""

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

    def rejected_checkpoint(self):
        return ('outputs/absent.ckpt', 'checkpoint_missing') if self.native else None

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

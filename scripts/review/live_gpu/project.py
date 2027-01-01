"""QA only. One nested Home project, one separate read-only Exchange input, one T4."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from live_gpu import accept
from live_gpu.evidence import observe_dispatch
from live_gpu.stopped_disks import EXCHANGE, transfer
from qa_dav import PROJECTS, QA, RESULTS, require, visit

CONFIG = b'2\n'
SAMPLES = b'-1,1\n0,3\n1,5\n'
COMMAND = 'python src/fit.py --data /input --epochs 20'
SCRIPT = b"""import argparse, csv, json, os
from pathlib import Path
import torch

p = argparse.ArgumentParser()
p.add_argument('--data', required=True)
p.add_argument('--epochs', type=int, required=True)
args = p.parse_args()
assert args.epochs == 20 and args.data == '/input'
assert os.statvfs(args.data).f_flag & os.ST_RDONLY
slope = int(Path('settings.txt').read_text())
with open(Path(args.data) / 'samples.csv') as f:
    rows = [[float(v) for v in row] for row in csv.reader(f)]
x, y = torch.tensor(rows, device='cuda').T
w = torch.zeros(2, device='cuda', requires_grad=True)
for epoch in range(args.epochs):
    loss = (w[0]*x + w[1] - y).square().mean()
    loss.backward()
    with torch.no_grad():
        w.sub_(0.3 * w.grad)
        w.grad.zero_()
assert abs(w[0].item() - slope) < .001 and abs(w[1].item() - 3) < .001
Path('outputs').mkdir(exist_ok=True)
Path('outputs/score.json').write_text(json.dumps(w.tolist()))
print('PASS nested entry and external read-only samples')
"""


class Project(accept.Run):
    script_bytes = SCRIPT
    root_files = {'settings.txt': CONFIG}
    sample_bytes = SAMPLES
    sample_name = 'samples.csv'
    success_message = 'PASS nested entry and external read-only samples'

    @property
    def name(self):
        return 'picker-' + self.data['run'].replace('-', '')[:12]

    @property
    def reason(self):
        return '平台验收 · 跨盘训练 · ' + self.data['run'][:12]

    def spec(self):
        return dict(
            project='projects/' + self.name,
            script='src/fit.py',
            args=['--data', '/input', '--epochs', '20'],
            input=self.name,
            input_source='exchange',
            cpu=1,
            memory_gib=2,
            minutes=5,
            gpu_tier='standard',
            gpu_count=1,
            launcher='python',
            environment='pytorch-2.7.1-cu128',
            training_grant_id=self.data['grant'],
        )

    def browser(self, session, action, body=None):
        if action not in ('choose', 'submit'):
            return super().browser(session, action, body)
        project = dict(name=self.name, command=COMMAND, cookies=self.files.cookies(),
                       distributed=self.cards == 4, memory=self.limits['memory_bytes'] >> 30)
        expected = dict(body, requirements=False) if body else None
        return super().browser(session, action, expected, project=project)

    def material(self, create=False):
        base = PROJECTS + '/' + self.name
        inputs = EXCHANGE + '/' + self.name
        folders = {base: {'src', *self.root_files}, base + '/src': {'fit.py'}, inputs: {self.sample_name}}
        blobs = {
            **{base + '/' + name: data for name, data in self.root_files.items()},
            base + '/src/fit.py': self.script_bytes,
            inputs + '/' + self.sample_name: self.sample_bytes,
        }
        if create:
            require(
                not self.files.exists(base) and not self.files.exists(inputs), 'fixture already exists'
            )
            for folder in folders:
                self.files.call('MKCOL', folder, [201])
            for path, data in blobs.items():
                self.files.call('PUT', path, [201], data=data, headers={'If-None-Match': '*'})
        for path, data in blobs.items():
            self.files.confirm(path, data)
        for folder, expect in folders.items():
            require(self.files.names(folder) == expect, 'fixture changed')
        print('PASS dedicated Home and Exchange fixtures')

    def result(self, job):
        require(
            self.success_message in job.get('log_tail', ''),
            'missing output',
        )
        base = RESULTS + '/' + self.data['task']
        self.files.confirm(base + '/src/fit.py', self.script_bytes)
        self.files.confirm(base + '/settings.txt', CONFIG)
        score = self.files.call('GET', base + '/outputs/score.json', [200]).content
        slope, offset = json.loads(score)
        require(abs(slope - 2) < 0.001 and abs(offset - 3) < 0.001, 'training failed')
        self.save(score=hashlib.sha256(score).hexdigest())
        print('PASS downloaded GPU result, fitted coefficients', round(slope, 5), round(offset, 5))

    def exercise(self, files, session, namespace, action):
        self.files = files
        if action == 'removed':
            from live_gpu.project_cleanup import check_removed

            check_removed(self)
            return
        if action == 'prepare':
            require(not self.data, 'existing receipt')
            accept.baseline(session, namespace)
            self.save(run=str(uuid4()), owner=QA, cards=1)
        require(self.data and 'clean' not in self.data, 'no active fixture')
        self.material(create=action == 'prepare')
        if action == 'measure':
            require('request' not in self.data, 'exercise disks before approval')
            accept.baseline(session, namespace)
            transfer(files, session, self.name + '/settings.txt', CONFIG)
            return
        if action in ('choose', 'prepare'):
            self.browser(session, 'choose')
            print('PASS signed-in Cloud picker, separate data and edited command, no job sent')
            return
        if action == 'start':
            require('request' not in self.data, 'use resume to inspect the existing approval')
            self.browser(session, 'choose')
        if action in ('start', 'resume'):
            self.approve(session, namespace)
            self.submit(session, namespace)
        require('task' in self.data, 'no recorded task')
        job = observe_dispatch(self, session, namespace)
        accept.baseline(session, namespace)
        self.result(job)
        self.browser(session, 'verify')
        print('PASS one approved run, GPU released and Cloud link verified')
        if action == 'cleanup':
            from live_gpu.project_cleanup import cleanup

            cleanup(self, self.script_bytes, CONFIG, self.sample_bytes)
            accept.baseline(session, namespace)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        'action',
        choices=[
            'manual',
            'prepare',
            'choose',
            'measure',
            'start',
            'resume',
            'verify',
            'cleanup',
            'removed',
        ],
    )
    args = parser.parse_args()
    with accept.trial() as (actor, namespace, session):
        run = Project(accept.OUTPUT / 'project.json', 1)
        if args.action == 'manual':
            access = accept.get(session, '/me/storage-access')
            require(
                access['cloud_exchange'] and not access['datasets'] and not access['models'],
                'QA drive permissions changed',
            )
            run.browser(session, 'manual')
            print('PASS manual entry, missing NAS grants, separate data and standalone script, no writes')
            return
        visit(
            actor, accept.auth.cloud, lambda files: run.exercise(files, session, namespace, args.action)
        )


if __name__ == '__main__':
    main()

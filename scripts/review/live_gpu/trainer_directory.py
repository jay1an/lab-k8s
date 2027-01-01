"""Single T4 acceptance of partial and complete Trainer directory handoffs."""

import argparse
from hashlib import sha256
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from live_gpu import accept, project
from live_gpu.owner_manifest import remove_verified
from live_gpu.project_cleanup import check_removed
from qa_dav import QA, RESULTS, require, visit

PARTS = {'trainer_state.json', 'optimizer.pt', 'scheduler.pt', 'pytorch_model.bin.index.json',
         'pytorch_model-00001-of-00002.bin', 'pytorch_model-00002-of-00002.bin'}


def inspect(files, root, step):
    path = f'outputs/checkpoint-{step}'
    folder = root + '/' + path
    names = PARTS - {'pytorch_model-00002-of-00002.bin'} if step == 19 else PARTS
    require(files.names(folder) == names, 'unexpected checkpoint files')
    tree, hashes, total = sha256(), {}, 0
    for name in sorted(names):
        blob = files.call('GET', folder + '/' + name, [200]).content
        require(0 < len(blob) < 65536, 'unexpected sample file size')
        total += len(blob)
        digest = sha256(blob)
        hashes[name] = digest.hexdigest()
        tree.update(name.encode() + bytes([0]) + digest.digest())
    return hashes, dict(path=path, directory=True, bytes=total, sha256=tree.hexdigest())


class Directory(project.Project):
    script_bytes = Path(__file__).with_name('examples').joinpath('train_directory.py').read_bytes()
    success_message = 'PASS QA sharded directory'
    parent = None

    @property
    def name(self):
        return self.parent.name if self.parent else super().name

    def spec(self):
        body = super().spec()
        if self.parent:
            body.update(gpu_type_id='tesla-t4-16gb', resume=dict(
                job_id=self.parent.data['task'], path='outputs/checkpoint-20', argument='--resume_from_checkpoint'))
        return body

    def rejected_checkpoint(self):
        return ('outputs/checkpoint-19', 'checkpoint_invalid') if self.parent else None

    def browser(self, session, action, body=None):
        if not self.parent or action not in ('choose', 'submit', 'missing'):
            return super().browser(session, action, body)
        return accept.Run.browser(
            self, session, action, body,
            project=dict(name=self.name, dataName=self.name, cookies=self.files.cookies(),
                         parent=self.parent.data['task']),
        )

    def result(self, job):
        epochs = '21 40' if self.parent else '1 20'
        require(job.get('can_resume') and self.success_message + ' ' + epochs in job['log_tail'],
                'training boundaries not confirmed')
        if self.parent:
            require(self.parent.data['grant'] != self.data['grant'] and
                    self.parent.data['proof'] == job.get('checkpoint'), 'incorrect directory handoff')
        root = RESULTS + '/' + self.data['task']
        self.files.confirm(root + '/src/fit.py', self.script_bytes)
        for name, data in self.root_files.items():
            self.files.confirm(root + '/' + name, data)
        outputs = {}
        for step in ((40,) if self.parent else (19, 20)):
            outputs['checkpoint-' + str(step)], proof = inspect(self.files, root, step)
        require(self.files.names(root + '/outputs') == outputs.keys(), 'foreign output')
        self.save(outputs=outputs, proof=proof)
        print('PASS GPU updates', epochs, 'directory bytes', proof['bytes'])


class AutomaticDirectory(Directory):
    # Old, deliberately opaque input in another family must not turn the
    # fresh Trainer steps into an ambiguous selection or reach torch.load.
    root_files = {**Directory.root_files, 'last.ckpt': b'QA copied input only'}

    def spec(self):
        body = super().spec()
        if self.parent:
            del body['resume']['path']
        return body


def retire(first, child):
    require(first.data['task'] != child.data['task'] and child.data.get('missing_verified') is True,
            'negative check or task missing')
    require(first.name == child.name and first.data['proof'] != child.data['proof'], 'unexpected outputs')
    source = {'src': {'fit.py': sha256(first.script_bytes).hexdigest()},
              **{name: sha256(data).hexdigest() for name, data in first.root_files.items()}}
    runs = {}
    for run in (first, child):
        runs[run.data['task']] = {'project': dict(source, outputs=run.data['outputs']),
                                  'console.log': 'log:' + run.success_message}
    samples = {first.sample_name: sha256(first.sample_bytes).hexdigest()}
    remove_verified(dict(projects={first.name: source}, LabRuns=runs, exchange={first.name: samples}))
    for run in (first, child):
        run.save(removed=True)
        check_removed(run)


def exercise(attempt, action, files, session, ns, automatic=False):
    trial = AutomaticDirectory if automatic else Directory
    prefix = 'trainer-auto' if automatic else 'trainer'
    first, child = (trial(accept.OUTPUT / f'{prefix}-{attempt}-{label}.json', 1)
                    for label in ('initial', 'continue'))
    first.files = child.files = files
    child.parent = first
    candidate = child if action == 'continue' else first
    # Project.exercise reconciles an existing request or submitted task. Its
    # grant can still be active when the local browser process is restarted.
    if action not in ('initial', 'continue') or 'request' not in candidate.data:
        accept.baseline(session, ns)
    require(accept.get(session, '/me/gpu-credits')['simulated'] is True, 'expected simulated credits')
    if action == 'removed':
        for run in (first, child):
            check_removed(run)
        return
    if action == 'prepare':
        require(not child.data, 'continuation already exists')
        return first.exercise(files, session, ns, 'prepare')
    require(first.data and not first.data.get('removed'), 'expected active QA project')
    if action in ('continue', 'cleanup'):
        require('proof' in first.data, 'missing original checkpoint')
        parent = accept.get(session, '/training/jobs/' + first.data['task'])
        require(parent['status'] == 'succeeded' and parent['spec'] == first.spec(), 'different parent')
        first.result(parent)
        if not child.data:
            require(action == 'continue', 'missing continuation')
            child.save(run=str(uuid4()), owner=QA, cards=1, parent=first.data['task'])
        require(child.data['parent'] == first.data['task'], 'wrong source')
        run = child
    else:
        run = first
    if 'task' in run.data or action == 'cleanup':
        phase = 'verify'
    else:
        phase = 'resume' if 'request' in run.data else 'start'
    run.exercise(files, session, ns, phase)
    accept.verify_simulation(session, run)
    if action == 'cleanup':
        retire(first, child)
    accept.baseline(session, ns)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'initial', 'continue', 'cleanup', 'removed'])
    parser.add_argument('--attempt', type=int, required=True, choices=range(1, 10))
    parser.add_argument('--automatic', action='store_true',
                        help='include a pre-existing checkpoint and resolve only fresh outputs')
    args = parser.parse_args()
    with accept.trial() as (actor, ns, session):
        visit(actor, accept.auth.cloud, lambda files: exercise(args.attempt, args.action, files, session, ns, args.automatic))


if __name__ == '__main__':
    main()

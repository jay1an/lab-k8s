"""End-to-end QA exercise of one dual-host run from a student project.

Use prepare, choose, start, verify and cleanup in order. The optional --fsdp
switch uses the downloadable script. The --worker-exit case ends one host
intentionally after a four-rank collective to check group cleanup. Keep the
same switches and attempt number when resuming. If interrupted with raised
limits, run restore before resume. Nothing here edits another user's data.
"""

import argparse
import hashlib
from io import BytesIO
import re
from zipfile import ZipFile
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from live_gpu import accept, distributed, project
from live_gpu.project_cleanup import check_removed, cleanup
from qa_dav import QA, RESULTS, require, visit


class PairProject(project.Project):
    planned_failure = False
    limits = distributed.PAIR_LIMITS
    loss_ratio = 0.001
    script_bytes = (Path(__file__).parent / 'examples/fit_distributed.py').read_bytes()
    sample_bytes = b'-1.5,0\n-1,1\n-.5,2\n0,3\n0,3\n.5,4\n1,5\n1.5,6\n'

    def spec(self):
        return dict(super().spec(), gpu_count=4, cpu=2, memory_gib=self.limits['memory_bytes'] >> 30,
                    launcher='torchrun', node_count=2)

    def issue_grant(self, manager, request_id, intent):
        require(self.data['request'] == request_id, 'unexpected approval')
        self.save(grant=self.browser(manager, 'approve', intent))
        print('PASS administrator reviewed 1/2/4 choices and issued one 4-card, 5-minute grant')

    def verify_result(self, session, namespace, job):
        accept.baseline(session, namespace)
        distributed.verify_streams(job)
        distributed.ledger(self, session, False, planned_failure=self.planned_failure)
        self.result(job)
        outputs = RESULTS + '/' + self.data['task'] + '/outputs'
        require(self.files.names(outputs) == {self.data.get('checkpoint', 'score.json')}, 'unexpected output')
        self.browser(session, 'verify')
        print('PASS shared project, separate read-only data, one downloadable output and two logs')

    def exercise(self, files, session, namespace, action):
        self.files = files
        if action == 'removed':
            check_removed(self)
            return
        if action == 'prepare':
            require(not self.data, 'existing project receipt')
            accept.baseline(session, namespace, self.cards)
            self.save(run=str(uuid4()), owner=QA, cards=self.cards)
        require(self.data and 'removed' not in self.data, 'no active fixture')
        self.material(create=action == 'prepare')
        if action == 'choose':
            self.browser(session, 'choose')
            print('PASS delayed Cloud scripts, same-name folders and distinct project/input selections')
            return
        if action == 'prepare':
            return
        if action == 'start':
            require('request' not in self.data, 'use resume with the same request')
            accept.baseline(session, namespace, self.cards)
        if action in ('start', 'resume') and 'task' not in self.data:
            with distributed.budget(self, namespace, session, False):
                if 'request' not in self.data:
                    self.browser(session, 'choose')
                    print('PASS both Cloud pickers, custom command, dual-host CPU and memory split')
                self.approve(session, namespace)
                self.submit(session, namespace)
                job = distributed.observe(self, namespace, session, False, planned_failure=self.planned_failure)
        else:
            require('task' in self.data, 'missing task')
            job = distributed.observe(self, namespace, session, False, planned_failure=self.planned_failure)
            distributed.reclaimed(self, namespace, session)
        self.verify_result(session, namespace, job)
        if action == 'cleanup':
            cleanup(self, self.script_bytes, project.CONFIG, self.sample_bytes)
            accept.baseline(session, namespace)


class WorkerExitProject(PairProject):
    planned_failure = True
    script_bytes = (Path(__file__).parent / 'examples/fail_one_host.py').read_bytes()
    success_message = 'PASS collective before planned failure'

    def result(self, job):
        base = RESULTS + '/' + self.data['task']
        self.files.confirm(base + '/src/fit.py', self.script_bytes)
        self.files.confirm(base + '/settings.txt', project.CONFIG)
        expected = b'{"sum":6}'
        self.files.confirm(base + '/outputs/score.json', expected)
        self.save(score=hashlib.sha256(expected).hexdigest())
        print('PASS original collective result available after planned exit')


class ShardedProject(PairProject):
    limits = dict(distributed.PAIR_LIMITS, memory_bytes=8 << 30)
    script_bytes = (accept.ROOT / 'web/lab-portal/src/examples/train_fsdp.py').read_bytes()
    sample_name = 'corpus.txt'
    sample_bytes = b'0123456789abcdef' * 64
    success_message = '所有分片恢复校验通过'
    loss_ratio = 0.25

    def result(self, job):
        log = job['log_tail']
        name = re.search(r'所有分片恢复校验通过 outputs/(fsdp-[a-z0-9_]{8}\.zip)', log)
        parts = re.findall(r'本地参数 (\d+)/(\d+)', log)
        require(len(parts) == 4 and len(set(parts)) == 1 and
                4 * int(parts[0][0]) == int(parts[0][1]) > 0 and name, 'incomplete sharding')
        base = RESULTS + '/' + self.data['task']
        self.files.confirm(base + '/src/fit.py', self.script_bytes)
        self.files.confirm(base + '/settings.txt', project.CONFIG)
        output = name[1]
        archive = self.files.call('GET', base + '/outputs/' + output, [200]).content
        require(1024 < len(archive) < 4 << 20, 'unexpected toy checkpoint size')
        # Never unpickle a downloaded checkpoint. Verify its envelope and CRCs.
        with ZipFile(BytesIO(archive)) as saved:
            expected = {'.metadata'} | {f'__{i}_0.distcp' for i in range(4)}
            require(len(saved.infolist()) == 5 and set(saved.namelist()) == expected and
                    all(0 < part.file_size < 4 << 20 for part in saved.infolist()) and
                    saved.testzip() is None, 'invalid DCP archive')
        self.save(score=hashlib.sha256(archive).hexdigest(), checkpoint=output)
        print('PASS per-rank/total parameters', *parts[0], 'four DCP files, metadata, ZIP bytes', len(archive))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'choose', 'start', 'resume', 'verify', 'cleanup',
                                            'removed', 'restore'))
    cases = parser.add_mutually_exclusive_group()
    cases.add_argument('--worker-exit', action='store_true', help='planned failure after one verified collective')
    cases.add_argument('--fsdp', action='store_true', help='the exact downloadable FSDP2 sample')
    parser.add_argument('--attempt', type=int, choices=range(1, 10), default=1)
    args = parser.parse_args()
    restore = args.action == 'restore'
    series, kind = 'project', PairProject
    if args.fsdp:
        series, kind = 'fsdp', ShardedProject
    elif args.worker_exit:
        series, kind = 'worker-exit', WorkerExitProject
    limits = kind.limits if restore else accept.LIMITS
    with accept.trial(limits=limits) as (actor, namespace, session):
        run = kind(accept.OUTPUT / f'pair-{series}-{args.attempt}.json', 4)
        if restore:
            with distributed.budget(run, namespace, session, True):
                return
        require(accept.get(session, '/me/gpu-credits').get('simulated') is True,
                'not in simulation mode')
        visit(actor, accept.auth.cloud, lambda files: run.exercise(files, session, namespace, args.action))


if __name__ == '__main__':
    main()

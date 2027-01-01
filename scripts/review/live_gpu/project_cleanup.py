"""Remove exactly the receipt's verified synthetic files via a new QA CPU workspace.

Cloud intentionally disallows deleting a project. Use the ordinary owner
interface, and verify *both* file trees and the training output before a
single unlink. Keep the job, the approval and the test receipt for audit.
"""

from hashlib import sha256
import re

from qa_dav import PROJECTS, RESULTS, require
from live_gpu.stopped_disks import EXCHANGE
from live_gpu.owner_manifest import remove_verified


def cleanup(run, source, config, samples, *, parent=None):
    require(
        re.fullmatch(r'picker-[a-f0-9]{12}', run.name)
        and re.fullmatch('[a-f0-9]{64}', run.data['score']),
        'invalid project receipt',
    )
    output_name = run.data.get('checkpoint', 'score.json')
    require(
        run.sample_name in ('samples.csv', 'corpus.txt') and
        (output_name in ('score.json', 'last.fsdp.zip') or re.fullmatch(r'fsdp-[a-z0-9_]{8}\.zip', output_name)),
        'unexpected test files',
    )
    receipts = [(run.data['task'], run.data['score'])]
    if parent:
        require(parent.name == run.name and parent.data.get('continuation') == run.path.name and
                parent.data.get('checkpoint') == output_name == 'last.fsdp.zip' and
                parent.data['task'] != run.data['task'] and re.fullmatch('[a-f0-9]{64}', parent.data['score']),
                'unexpected continuation')
        receipts.append((parent.data['task'], parent.data['score']))
    for task, _ in receipts:
        require(re.fullmatch('[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', task), 'invalid task')
    project = {'src': {'fit.py': sha256(source).hexdigest()}, 'settings.txt': sha256(config).hexdigest()}
    runs = {}
    for task, score in receipts:
        shape = {'project': dict(project, outputs={output_name: score}),
                 'console.log': 'log:' + run.success_message}
        if run.cards == 4:
            shape['console-peer.log'] = 'log'
        runs[task] = shape
    inputs = {run.sample_name: sha256(samples).hexdigest()}
    remove_verified(dict(projects={run.name: project}, LabRuns=runs, exchange={run.name: inputs}))
    if parent:
        parent.save(removed=True)
    run.save(removed=True)
    check_removed(run)


def check_removed(run):
    # List the parent first. Nextcloud's cached direct path may still refer
    # to the pre-workspace state until its external directory is refreshed.
    require(run.data.get('removed'), 'missing workspace cleanup receipt')
    for parent, name in ((PROJECTS, run.name), (EXCHANGE, run.name), (RESULTS, run.data['task'])):
        require(
            name not in run.files.names(parent) and not run.files.exists(parent + '/' + name),
            'fixture still visible',
        )
    run.save(clean=True)
    print('PASS no test folders left in Cloud')

"""Remove exactly the receipt's verified synthetic files via a new QA CPU workspace.

Cloud intentionally disallows deleting a project. Use the ordinary owner
interface, and verify *both* file trees and the training output before a
single unlink. Keep the job, the approval and the test receipt for audit.
"""

from hashlib import sha256
import re

from qa_dav import PROJECTS, RESULTS, require
from live_gpu.stopped_disks import EXCHANGE

CLEAN = """
import re, stat
if os.getuid() != 31101 or not __debug__:
    raise RuntimeError('unexpected test workspace')

def directory(path):
    assert not path.is_symlink() and path.is_dir()
    assert path.stat().st_uid == os.getuid()
    return path

def names(path):
    return {file.name for file in directory(path).iterdir()}

def file(path, expected=None):
    meta = path.lstat()
    assert stat.S_ISREG(meta.st_mode) and meta.st_uid == os.getuid() and meta.st_nlink == 1
    assert 0 < meta.st_size < (4 << 20 if path.name == output_name else 65536)
    if expected is not None:
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected

def project(root, output):
    assert names(root) == {'src', 'settings.txt'} | ({'outputs'} if output else set())
    assert names(root/'src') == {'fit.py'}
    file(root/'src'/'fit.py', script)
    file(root/'settings.txt', config)
    if output:
        assert names(root/'outputs') == {output_name}
        file(root/'outputs'/output_name, score)

origin = directory(Path('projects')) / name
run = directory(Path('LabRuns')) / task
data = Path('/exchange') / name
assert not Path('/exchange').is_symlink()
assert names(data) == {sample_name}
file(data/sample_name, samples)
project(origin, False)
required = {'console.log', 'project'}
if distributed:
    required.add('console-peer.log')
    file(run/'console-peer.log')
assert names(run) in (required, required | {'packages'})
file(run/'console.log')
assert success_message in (run/'console.log').read_text()
project(run/'project', True)
if 'packages' in names(run):
    assert not names(run/'packages')

for base in [origin, run/'project']:
    (base/'src'/'fit.py').unlink()
    (base/'src').rmdir()
    (base/'settings.txt').unlink()
(run/'project'/'outputs'/output_name).unlink()
(run/'project'/'outputs').rmdir()
(run/'project').rmdir()
(run/'console.log').unlink()
if distributed:
    (run/'console-peer.log').unlink()
if 'packages' in names(run):
    (run/'packages').rmdir()
run.rmdir()
origin.rmdir()
(data/sample_name).unlink()
data.rmdir()
assert not any(os.path.lexists(p) for p in [origin, run, data])
"""


def cleanup(run, source, config, samples):
    from r76 import workspace

    require(
        re.fullmatch(r'picker-[a-f0-9]{12}', run.name)
        and re.fullmatch('[a-f0-9]{64}', run.data['score']),
        'invalid project receipt',
    )
    output_name = run.data.get('checkpoint', 'score.json')
    require(
        run.sample_name in ('samples.csv', 'corpus.txt') and
        (output_name == 'score.json' or re.fullmatch(r'fsdp-[a-z0-9_]{8}\.zip', output_name)),
        'unexpected test files',
    )
    values = dict(
        output_name=output_name,
        sample_name=run.sample_name,
        success_message=run.success_message,
        name=run.name,
        distributed=run.cards == 4,
        task=run.data['task'],
        score=run.data['score'],
        script=sha256(source).hexdigest(),
        config=sha256(config).hexdigest(),
        samples=sha256(samples).hexdigest(),
    )
    program = ''.join(f'{k}={v!r}\n' for k, v in values.items()) + CLEAN
    errors = []

    def inside(session, env):
        try:
            require(env == 'cpu', 'expected QA CPU only')
            workspace.web.trials().t.terminal(session, program)
            print('PASS exact test trees and result checked and removed by owner')
        except (Exception, SystemExit) as exc:
            errors.append(exc)

    workspace.trial(inside)
    if errors:
        raise errors[0]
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

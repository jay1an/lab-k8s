"""Compare the actual mounted Home to the QA upload and the real training output."""
import argparse
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import sys
from urllib.parse import quote
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from r76 import roundtrip as rt

require = rt.require

# Files created by this test exist only in its own randomly named QA directory.
SAMPLE = {
    '.private': b'hidden',
    '.git/index': b'git',
    '.venv/info.txt': b'environment',
    'test-python/pyvenv.cfg': b'test',
    'test-python/private.txt': b'virtualenv',
    'analysis/conda-meta/item.json': b'{}',
    'analysis/note.txt': b'conda',
    '__pycache__/module.pyc': b'cache',
    'data/cache/build.txt': b'generated',
    'data/样本.txt': b'visible',
    'from-coder.py': b'print("from Coder")\n',
}

def notebook():
    # A valid notebook with a large saved text output forces a multi-part transfer.
    output = dict(output_type='stream', name='stdout', text=['a' * (6 * 1024 * 1024)])
    cell = dict(cell_type='code', execution_count=1, source=['print("test")'], metadata={}, outputs=[output])
    return json.dumps(dict(nbformat=4, nbformat_minor=4, cells=[cell], metadata={})).encode()


def chunks(files, data):
    content = notebook()
    path = rt.PROJECTS + '/' + data['name'] + '/demo.ipynb'
    if not files.exists(path):
        destination = files.base + quote(path)
        upload = rt.BASE + '/remote.php/dav/uploads/' + files.uid + '/r76-' + secrets.token_hex(14)
        headers = {'Destination': destination, 'OC-Total-Length': str(len(content))}

        def send(method, suffix, expected, **kwargs):
            reply = files.session.request(method, upload + suffix, allow_redirects=False, timeout=60, **kwargs)
            print(method, 'HTTP', reply.status_code)
            require(reply.status_code in expected, 'chunk transfer failed on ' + method)

        send('MKCOL', '', [201], headers=headers)
        try:
            size = 5 * 1024 * 1024
            for number, start in enumerate(range(0, len(content), size), 1):
                send('PUT', '/' + str(number), [201], headers=headers, data=content[start:start + size])
            send('MOVE', '/.file', [201], headers={**headers, 'Overwrite': 'F', 'X-OC-Mtime': '1700000000'})
        except BaseException:
            # This uploads collection was created by this call. Never remove a destination here.
            send('DELETE', '', [204, 404])
            raise
    files.confirm(path, content)
    data['notebook'] = True
    rt.save(data)
    print('PASS chunked Notebook in Files, downloaded', len(content), 'identical bytes')


# Every path must be checked against the original receipt before cleanup.
PROGRAM = """
def directory(p):
    assert not p.is_symlink() and p.is_dir() and p.stat().st_uid == os.getuid()
def names(p):
    directory(p)
    return {f.name for f in p.iterdir()}
def regular(p):
    assert not p.is_symlink() and p.is_file() and p.stat().st_uid == os.getuid()
def digest(p, expected):
    regular(p)
    assert hashlib.sha256(p.read_bytes()).hexdigest() == expected
def scripts(p):
    directory(p)
    digest(p/'train.py', train)
    digest(p/'mtime.py', updated)
def run_dir(task, required):
    directory(Path('LabRuns'))
    run = Path('LabRuns')/task
    assert not run.is_symlink()
    if not required and not run.exists():
        return
    assert names(run) <= {'console.log', 'project', 'packages'}
    for part in ['console.log', 'packages']:
        if part in names(run):
            if part == 'console.log':
                regular(run/part)
            else:
                assert not names(run/part)
    project = run/'project'
    if required or 'project' in names(run):
        scripts(project)
        expected = {'mtime.py', 'train.py'}
        if required:
            expected.add('outputs')
            assert names(project/'outputs') == {weight}
            digest(project/'outputs'/weight, output_sha)
        assert names(project) == expected
    return run
assert os.getuid() == 31101
directory(Path('projects'))
folder = Path('projects')/fixture
scripts(folder)
runs = [run_dir(task, True)]
if cancelled:
    runs.append(run_dir(cancelled, False))
"""

SETUP = """
for path, content in sample.items():
    f = folder/path
    for part in reversed(f.relative_to(folder).parents):
        (folder/part).mkdir(exist_ok=True)
        directory(folder/part)
    if not os.path.lexists(f):
        with f.open('xb') as stream:
            stream.write(content)
    regular(f)
    assert f.read_bytes() == content
if not os.path.lexists(folder/'linked'):
    (folder/'linked').symlink_to('.private')
if not os.path.lexists(folder/'hard-linked'):
    (folder/'hard-linked').hardlink_to(folder/'.private')
"""

CHECK = """
expected = {Path(p) for p in sample} | {Path(p) for p in ('linked', 'hard-linked', 'train.py', 'mtime.py')}
if notebook_sha:
    expected.add(Path('demo.ipynb'))
    digest(folder/'demo.ipynb', notebook_sha)
dirs = {p for item in expected for p in item.parents}
for d in dirs:
    assert names(folder/d) == {p.name for p in expected | dirs if p.parent == d and p != d}
for path, content in sample.items():
    regular(folder/path)
    assert (folder/path).read_bytes() == content
assert (folder/'linked').is_symlink() and os.readlink(folder/'linked') == '.private'
regular(folder/'hard-linked')
assert os.path.samefile(folder/'hard-linked',folder/'.private')
"""

CLEANUP = """
import shutil
assert shutil.rmtree.avoids_symlink_attacks
for path in [folder] + runs:
    if path is not None:
        shutil.rmtree(path)
        assert not os.path.lexists(path)
"""


def program(data, cleanup):
    sample = rt.EXAMPLE.read_bytes()
    params = dict(task=data['task'], cancelled=data.get('cancelled'), weight=data['weight'],
                  notebook_sha=hashlib.sha256(notebook()).hexdigest() if data.get('notebook') else None,
                  output_sha=data['sha'], fixture=data['name'], sample=SAMPLE,
                  train=hashlib.sha256(sample).hexdigest(),
                  updated=hashlib.sha256(sample + b'\n# updated in Cloud\n').hexdigest())
    source = '\n'.join(k + '=' + repr(v) for k, v in params.items()) + '\n'
    return source + PROGRAM + ('' if cleanup else SETUP) + CHECK + (CLEANUP if cleanup else '')


def check_download(files, path, visible):
    """Exercise Files' actual folder download, including nested paths."""
    response = files.call('GET', path, [200], headers={'Accept': 'application/zip'})
    prefix = path.split('/')[-1] + '/'
    folders = {prefix} | {prefix + item.split('/')[0] + '/' for item in visible if '/' in item}
    expected = folders | {prefix + item for item in visible}
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        require(set(archive.namelist()) == expected and len(archive.namelist()) == len(expected),
                'unexpected entries in directory download')
        for name, value in visible.items():
            content = archive.read(prefix + name)
            actual = content if isinstance(value, bytes) else hashlib.sha256(content).hexdigest()
            require(actual == value, 'directory download differs from original')


def check(files, data):
    folder = rt.PROJECTS + '/' + data['name']
    extra = {'demo.ipynb': notebook()} if data.get('notebook') else {}
    require(files.names(folder) == {'train.py', 'mtime.py', 'from-coder.py', 'data'} | set(extra),
            'unexpected project listing')
    require(files.names(folder + '/data') == {'样本.txt'}, 'unexpected nested listing')
    for name in ('from-coder.py', 'data/样本.txt'):
        files.confirm(folder + '/' + name, SAMPLE[name])
    print('PASS new files from Coder, including UTF-8 names')
    for rel in ['.private', '.git', '.venv', 'test-python', 'analysis', '__pycache__', 'data/cache',
                'linked', 'hard-linked']:
        require(not files.exists(folder + '/' + rel), 'excluded QA path visible')
    print('PASS environments, caches, dot names and links not visible')
    sample = rt.EXAMPLE.read_bytes()
    scripts = {'train.py': sample, 'mtime.py': sample + b'\n# updated in Cloud\n'}
    check_download(files, folder, {**scripts, **extra, 'from-coder.py': SAMPLE['from-coder.py'],
                                   'data/样本.txt': SAMPLE['data/样本.txt']})
    check_download(files, rt.RESULTS + '/' + data['task'], {**scripts, 'outputs/' + data['weight']: data['sha']})
    print('PASS both folder downloads include exactly the expected files and checksums')


def removed(files, data):
    for root, name in ((rt.PROJECTS, data['name']), (rt.RESULTS, data['task'])):
        require(name not in files.names(root) and not files.exists(root + '/' + name),
                'QA folder still visible after cleanup')
    print('PASS Cloud listings and direct paths reflect removal in Coder')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('setup', 'verify', 'chunks', 'cleanup', 'removed'))
    args = parser.parse_args()
    data = rt.receipt()
    if args.action == 'removed':
        require(data.get('clean'), 'cleanup first')
        rt.visit(lambda files: removed(files, data))
        return
    require(not data.get('clean') and data.get('sha'), 'need open trial after training and download')
    if args.action in ('verify', 'chunks'):
        if args.action == 'chunks':
            require(data.get('checked'), 'verify fixture before testing chunks')
            rt.visit(lambda files: chunks(files, data))
        rt.visit(lambda files: check(files, data))
        return
    cleanup = args.action == 'cleanup'
    if cleanup:
        require(data.get('checked'), 'verify before removing QA paths')
    failures = []

    def inside(session, env):
        # Allow the normal test lifecycle to remove this trial even on check failure.
        try:
            require(env == 'cpu', 'QA CPU only')
            rt.t.terminal(session, program(data, cleanup))
            print('PASS same project and model SHA-256 in a new Coder workspace')
            if not cleanup:
                rt.visit(lambda files: check(files, data))
        except (Exception, SystemExit) as exc:
            failures.append(exc)

    rt.workspace.trial(inside)
    if failures:
        raise failures[0]
    if cleanup:
        data['clean'] = True
        print('PASS removed exactly the identified QA sample and job outputs')
    else:
        rt.visit(lambda files: check(files, data))
        data['checked'] = True
    rt.save(data)
    if cleanup:
        rt.visit(lambda files: removed(files, data))


if __name__ == '__main__':
    os.umask(0o077)
    with rt.RECEIPT.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        main()

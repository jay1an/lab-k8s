"""Build the exact offline service sources from Git without embedding worktree data."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_files
from release_bundle import MAX_EXECUTABLE


root = Path(__file__).resolve().parents[3]
target = root / 'target/r58'
revision = '6a2c9627daba7b016d342e617eeed189bb5bbfd9'
revisions = {
    'lab-policy': '676d1b8088abf19a5438fb84c6ffc83e16c9d6de',
    'lab-runtime': '46a4b09ac918de8c4b16263f7d257094b016e016',
}
services = {'lab-runtime': './cmd/lab-runtime', 'lab-policy': './cmd/lab-policy', 'lab-resources': '.'}


GO = root.parent / 'tools/go/bin/go'
if not GO.is_file():
    GO = 'go'


def go_environment(source=None):
    # A maintainer's tags, target architecture and user-wide go env can change
    # bytes even for identical Git inputs. Reuse only the offline cache paths.
    keep = ('PATH', 'HOME', 'TMPDIR', 'XDG_CACHE_HOME', 'GOCACHE', 'GOMODCACHE', 'GOPATH', 'GOMAXPROCS')
    source = os.environ if source is None else source
    env = {key: source[key] for key in keep if key in source}
    env.update(GOENV='off', GOPROXY='off', GOTOOLCHAIN='local', GOWORK='off',
               GOOS='linux', GOARCH='amd64', GOAMD64='v1', CGO_ENABLED='0')
    return env


def sibling_modules(manifest):
    """Allow only the repository's sibling modules, never host paths."""
    result = set()
    for replacement in manifest.get('Replace') or []:
        target = replacement['New']
        if target.get('Version'):
            continue
        match = re.fullmatch(r'\.\./([a-z0-9]+(?:-[a-z0-9]+)*)', target['Path'])
        if not match or replacement['Old']['Path'] != 'lab.internal/' + match[1]:
            raise ValueError('unsupported local Go replacement')
        result.add('services/' + match[1])
    return sorted(result)


def validate_source(app, rev):
    if app not in services or not re.fullmatch('[a-f0-9]{40}', rev):
        raise ValueError('unknown service or revision')


def service_sources(app, rev, *, env=None):
    """Resolve the selected revision's module graph. Never borrow modules from HEAD."""
    validate_source(app, rev)
    module = 'services/' + app
    payload = subprocess.check_output(
        ['git', 'show', f'{rev}:{module}/go.mod'], cwd=root, env=env, timeout=30
    )
    manifest = subprocess.check_output(
        [GO, 'mod', 'edit', '-json', '/dev/stdin'], input=payload, cwd=root,
        env=go_environment(env), timeout=30,
    )
    return [module, *sibling_modules(json.loads(manifest))]


def filename(app, rev, collector):
    validate_source(app, rev)
    if collector and app != 'lab-resources':
        raise ValueError('the collector belongs to Resources')
    return ('gpu-collector' if collector else app) + '-' + rev[:12]


def verified(data, expected):
    if expected is not None and hashlib.sha256(data).hexdigest() != expected:
        raise RuntimeError('service build digest mismatch, local release files unchanged')
    return data


def compile_program(app, rev, *, collector=False, expected=None, env=None):
    """Rebuild from the pinned source without reading or writing release files."""
    name = filename(app, rev, collector)
    paths = service_sources(app, rev, env=env)
    program = './collector' if collector else services[app]
    with tempfile.TemporaryDirectory(prefix='service-build-', dir=env.get('TMPDIR') if env else None) as folder:
        output = Path(folder) / name
        archive = subprocess.check_output(['git', 'archive', rev, '--', *paths], cwd=root, env=env, timeout=60)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tf:
            tf.extractall(folder, filter='data')
        subprocess.run(
            [GO, 'build', '-buildvcs=false', '-trimpath', '-ldflags=-s -w', '-o', output, program],
            cwd=Path(folder) / 'services' / app,
            env=go_environment(env),
            check=True,
            timeout=360,
        )
        return verified(release_files.read(output, MAX_EXECUTABLE), expected)


def build(app, rev=None, *, collector=False, expected=None):
    rev = rev or revisions.get(app, revision)
    output = target / filename(app, rev, collector)
    data = compile_program(app, rev, collector=collector, expected=expected)
    target.mkdir(parents=True, mode=0o700, exist_ok=True)
    release_files.check_directory(target)
    release_files.preserve(output, data, executable=True)
    print(output.name, hashlib.sha256(data).hexdigest())
    return output


def program(app, rev, expected, *, collector=False):
    """The rollout may reuse a verified program, but never replace a conflicting one."""
    path = target / filename(app, rev, collector)
    if not re.fullmatch('[a-f0-9]{64}', expected):
        raise ValueError('invalid service digest')
    try:
        release_files.check_directory(target)
        data = release_files.read(path, MAX_EXECUTABLE)
    except FileNotFoundError:
        build(app, rev, collector=collector, expected=expected)
        data = release_files.read(path, MAX_EXECUTABLE)
    return verified(data, expected)


if __name__ == '__main__':
    argparse.ArgumentParser(
        description='Build the historical R58 binaries. Check current pins with scripts/review/service_builds.py.'
    ).parse_args()
    os.umask(0o077)
    for service in services:
        build(service)

"""Build the exact offline service sources from Git without embedding worktree data."""

import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

root = Path(__file__).resolve().parents[3]
target = root / 'target/r58'
revision = '6a2c9627daba7b016d342e617eeed189bb5bbfd9'
revisions = {
    'lab-policy': '676d1b8088abf19a5438fb84c6ffc83e16c9d6de',
    'lab-runtime': '46a4b09ac918de8c4b16263f7d257094b016e016',
}
services = {'lab-runtime': './cmd/lab-runtime', 'lab-policy': './cmd/lab-policy', 'lab-resources': '.'}


GO = root.parent / 'tools/go/bin/go'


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


def service_sources(app, rev):
    """Resolve the selected revision's module graph. Never borrow modules from HEAD."""
    if app not in services or not re.fullmatch('[a-f0-9]{40}', rev):
        raise ValueError('unknown service or revision')
    module = 'services/' + app
    payload = subprocess.check_output(['git', 'show', f'{rev}:{module}/go.mod'], cwd=root)
    manifest = subprocess.check_output(
        [GO, 'mod', 'edit', '-json', '/dev/stdin'], input=payload, cwd=root,
        env=dict(os.environ, GOPROXY='off', GOTOOLCHAIN='local', GOWORK='off'),
    )
    return [module, *sibling_modules(json.loads(manifest))]


def build(app, rev=None, *, collector=False):
    rev = rev or revisions.get(app, revision)
    paths = service_sources(app, rev)
    target.mkdir(mode=0o700, exist_ok=True)
    if collector and app != 'lab-resources':
        raise ValueError('the collector belongs to Resources')
    program = './collector' if collector else services[app]
    output = target / (('gpu-collector' if collector else app) + '-' + rev[:12])
    with tempfile.TemporaryDirectory(dir=target) as path:
        archive = subprocess.check_output(
            ['git', 'archive', rev, '--', *paths], cwd=root
        )
        with tarfile.open(fileobj=io.BytesIO(archive)) as tf:
            tf.extractall(path, filter='data')
        subprocess.run(
            [
                GO,
                'build',
                '-buildvcs=false',
                '-trimpath',
                '-ldflags=-s -w',
                '-o',
                output,
                program,
            ],
            cwd=Path(path) / 'services' / app,
            env=dict(os.environ, GOPROXY='off', GOTOOLCHAIN='local', GOWORK='off', CGO_ENABLED='0'),
            check=True,
        )
    print(output.name, hashlib.sha256(output.read_bytes()).hexdigest())
    return output


if __name__ == '__main__':
    for service in services:
        build(service)

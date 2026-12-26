"""Build the exact offline service sources from Git without embedding worktree data."""

import hashlib
import io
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


HARDWARE = 'services/training-hardware'


def service_sources(app, rev):
    """Older releases predate the shared module. Never borrow it from HEAD."""
    paths = ['services/' + app]
    if app in ('lab-policy', 'lab-runtime'):
        found = subprocess.check_output(
            ['git', 'ls-tree', '-d', '--name-only', rev, '--', HARDWARE], cwd=root, text=True
        ).strip()
        if found == HARDWARE:
            paths.append(HARDWARE)
    return paths


def build(app, rev=None, *, collector=False):
    rev = rev or revisions.get(app, revision)
    if app not in services or not re.fullmatch('[a-f0-9]{40}', rev):
        raise ValueError('unknown service or revision')
    target.mkdir(mode=0o700, exist_ok=True)
    if collector and app != 'lab-resources':
        raise ValueError('the collector belongs to Resources')
    program = './collector' if collector else services[app]
    output = target / (('gpu-collector' if collector else app) + '-' + rev[:12])
    with tempfile.TemporaryDirectory(dir=target) as path:
        archive = subprocess.check_output(
            ['git', 'archive', rev, '--', *service_sources(app, rev)], cwd=root
        )
        with tarfile.open(fileobj=io.BytesIO(archive)) as tf:
            tf.extractall(path, filter='data')
        subprocess.run(
            [
                root.parent / 'tools/go/bin/go',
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

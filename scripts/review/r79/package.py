"""Rebuild the committed student operator and test it away from the control node.

Uses Git history, the local Go toolchain and cached Go dependencies at build
time. The release itself is checked without any of those, or a kubeconfig.
"""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'operations/r79'))
import worker_package as package


def verify(revision):
    artifacts = package.materialize(revision)
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder) / 'maintainer-b'
        home.mkdir(mode=0o700)
        parent = home / 'project' / 'target' / 'r79-operator' / 'releases'
        parent.mkdir(mode=0o700, parents=True)
        root = parent / revision
        checksum = package.assemble(root, artifacts)
        package.validate(root, checksum)
        clean = dict(
            HOME=str(home),
            USER=home.name,
            LOGNAME=home.name,
            PATH=str(home / 'empty'),
            LANG='C.UTF-8',
            KUBECONFIG=os.devnull,
        )
        for script, args in [(package.LAUNCH, ['--help']), (package.WORKER, ['--offline'])]:
            report = subprocess.check_output(
                [sys.executable, '-IBu', root / script, *args], cwd=home, env=clean, text=True, timeout=90
            )
            if script == package.WORKER:
                package.require('PASS packaged' in report, 'worker did not check the package')
                print(report.strip())
        package.validate(root, checksum)
        print('PASS operator package', revision[:12], len(artifacts), 'files', checksum)


if __name__ == '__main__':
    os.umask(0o077)
    revision = subprocess.check_output(
        ['git', 'rev-parse', '--verify', 'HEAD'], cwd=package.ROOT, text=True
    )
    verify(revision.strip())

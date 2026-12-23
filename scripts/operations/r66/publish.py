"""Keep R65 checks and exercise a real first visit from a terminal link before and after the switch."""
from pathlib import Path
import runpy
import subprocess
import sys

parent = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'r65' / 'publish.py'))
portal = parent['portal']
revision = '9e52977a0a212f0703b3bdf0f814f74b39fc84a8'
dist = portal.root / 'target/r66' / ('portal-' + revision) / 'web/lab-portal/dist'
digest = 'eb68acb64a92df99add9ffdec454b726faa9c1108f2f908fe3ea444360c7fbdd'
prior = 'portal-r65-884ef33c118f'


def verify(*preview):
    parent['verify'](*preview)
    args = ['--preview=' + str(preview[1])] if preview else []
    subprocess.run(['node', portal.root / 'scripts/review/r66/student.cjs', 'exchange', *args],
                   check=True, cwd=portal.root, timeout=145)


if __name__ == '__main__':
    portal.require(len(sys.argv) == 2 and sys.argv[1] in ('--check', '--verify', '--release'), 'mode')
    portal.require(portal.services.k('config', 'current-context') == 'kubernetes-admin@lab-gpu-cloud', 'context')
    if sys.argv[1] != '--verify':
        verify('--preview', dist)
    portal.publish(dist, revision, digest, 'r66', prior, verify, sys.argv[1])

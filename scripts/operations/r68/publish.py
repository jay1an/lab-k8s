"""Deploy the scoped training application without granting resources or running a job."""
from pathlib import Path
import runpy
import subprocess
import sys

parent = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'r66' / 'publish.py'))
portal = parent['portal']
revision = 'b6030ad5deb3c1cf511ada9f65bd61a01673eac1'
dist = portal.root / 'target/r68' / ('portal-' + revision) / 'web/lab-portal/dist'
digest = 'f41c29ee8f673e25de4e437ee6920a8b7b932314aedce66f1140fa1596b5cfd8'
prior = 'portal-r66-853100d9ad83'


def verify(*preview):
    parent['verify'](*preview)
    subprocess.run([sys.executable, '-IBu', portal.root / 'scripts/review/r59/portal.py',
                    *preview, '--user', 'qa', '--pages', 'taskapply', 'taskpast', 'apply', '--widths',
                    '320', '390', '1360', '--strict', '--label', 'r68-publish', '--no-screens'],
                   cwd=portal.root, timeout=140, check=True)


if __name__ == '__main__':
    portal.require(len(sys.argv) == 2 and sys.argv[1] in ('--check', '--verify', '--release'), 'mode')
    portal.require(portal.services.k('config', 'current-context') == 'kubernetes-admin@lab-gpu-cloud', 'context')
    if sys.argv[1] != '--verify':
        subprocess.run(['node', portal.root / 'scripts/review/r68/layout.cjs', dist],
                       cwd=portal.root, check=True, timeout=45)
        verify('--preview', dist)
    portal.publish(dist, revision, digest, 'r68', prior, verify, sys.argv[1])

"""R59 staged asset rollout. Verify the old and new entry points without changing user data."""
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
root = here.parents[2]
sys.path.insert(0, str(here.parent / 'r58'))
import services
from portal_assets import publish, require

revision = 'e1f04c60f0bc75551cd03f0d6b6c3d1eb32e6fab'
dist = root / 'target/r59' / ('portal-' + revision) / 'web/lab-portal/dist'
digest = '821950cae3416b0cedf2e58d29d736b1343c4ca97002c241631f4e55450f8317'
prior = 'portal-r58-66d0288a5012'


def verify(*preview):
    services.health(True)
    services.catalogs()
    for suite, options in (
        ('r57/browser.py', ()),
        ('r58/portal.py', ()),
        ('r59/portal.py', ('--user', 'a', '--pages', 'home', 'work', 'storage', 'submit')),
        ('r59/portal.py', ('--user', 'admin', '--pages', 'home', 'versions', 'approvals')),
    ):
        args = (*options, '--widths', '390', '1360', '--no-screens', '--strict') if options else ()
        subprocess.run([sys.executable, '-IBu', root / 'scripts/review' / suite, *preview, *args],
                       cwd=root, timeout=180, check=True)


if __name__ == '__main__':
    require(len(sys.argv) == 2 and sys.argv[1] in ('--check', '--verify', '--release'), 'mode')
    require(services.k('config', 'current-context') == 'kubernetes-admin@lab-gpu-cloud', 'context')
    if sys.argv[1] != '--verify':
        verify('--preview', dist)
    publish(dist, revision, digest, 'r59', prior, verify, sys.argv[1])

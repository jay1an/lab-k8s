"""R65 portal. Confirm the previous features and the stopped GPU schedule before and after the HTML switch."""
from pathlib import Path
import runpy
import subprocess
import sys

old = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'r64' / 'publish.py'))
portal = old['portal']
revision = '7e64d4b8589120d6917de13bb6520d2208a55d18'
dist = portal.root / 'target/r65' / ('portal-' + revision) / 'web/lab-portal/dist'
digest = '4c0965255b9dda6847cccaf16b95df2a1b47a4ad23bf48fdd86070a38550ba15'
prior = 'portal-r64-3db50170cfba'


def verify(*preview):
    old['verify'](*preview)
    # Read-only on the older student workspace. Writes belong to the separate
    # short-lived R44 test, never to the deployment checks.
    subprocess.run([sys.executable, '-IBu', portal.root / 'scripts/review/r59/portal.py', *preview,
                    '--user', 'b', '--pages', 'schedule', 'disk', '--widths', '320', '390', '1360',
                    '--label', 'r65-publish', '--strict', '--no-screens'],
                   check=True, cwd=portal.root, timeout=130)


if __name__ == '__main__':
    portal.require(len(sys.argv) == 2 and sys.argv[1] in ('--check', '--verify', '--release'), 'mode')
    portal.require(portal.services.k('config', 'current-context') == 'kubernetes-admin@lab-gpu-cloud', 'context')
    if sys.argv[1] != '--verify':
        verify('--preview', dist)
    portal.publish(dist, revision, digest, 'r65', prior, verify, sys.argv[1])

"""Deploy the owner-only job history and new workspace actions using the staged HTML switch."""
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here), str(here.parent / 'r59')]
import portal
import history

revision = 'c876909a8f211a63391497a0f3d71fcf36dca9fe'
dist = portal.root / 'target/r64' / ('portal-' + revision) / 'web/lab-portal/dist'
digest = 'e275113540a3203a2aa42608112e8053fc0a382f73c7aa6c26b5fff19bfadca3'
prior = 'portal-r62-ae275d20f7c4'


def verify(*preview):
    # Confirm the compatible list API before checking the real task pages.
    history.svc.gateway_ready(history.digest)
    history.verify_history()
    portal.verify(*preview)
    subprocess.run([sys.executable, '-IBu', portal.root / 'scripts/review/r59/portal.py', *preview,
                    '--user', 'qa', '--pages', 'jobflow', '--widths', '390', '1360', '--label', 'r64-publish',
                    '--strict', '--no-screens'], check=True, cwd=portal.root, timeout=130)


if __name__ == '__main__':
    portal.require(len(sys.argv) == 2 and sys.argv[1] in ('--check', '--verify', '--release'), 'mode')
    portal.require(portal.services.k('config', 'current-context') == 'kubernetes-admin@lab-gpu-cloud', 'context')
    if sys.argv[1] != '--verify':
        verify('--preview', dist)
    portal.publish(dist, revision, digest, 'r64', prior, verify, sys.argv[1])

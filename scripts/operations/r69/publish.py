"""Roll out the project input picker only while the matching read-only job mounts are supported."""
from pathlib import Path
import runpy
import subprocess
import sys

parent = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'r68' / 'publish.py'))
portal = parent['portal']
revision = '3ffa3098c2a24aedc989481b79a6c5cb2937030d'
dist = portal.root / 'target/r69' / ('portal-' + revision) / 'web/lab-portal/dist'
digest = '98c10edd02e609fa4d5bc95fb97296b1e328334698e806b52fc73699276154d0'
prior = 'portal-r68-0e112b4c139b'
runtime = '5d2d186f0c9e45a750b3428d34fb8bd510fa23b97580f11e6c564db0ef94e684'


def check_runtime():
    svc = portal.services
    installed = svc.current(svc.ns[svc.runtime], svc.runtime)
    portal.require(installed['metadata']['annotations'].get(svc.versionKey) == runtime, 'unexpected Runtime')


def verify(*preview):
    check_runtime()
    parent['verify'](*preview)
    subprocess.run([sys.executable, '-IBu', portal.root / 'scripts/review/r59/portal.py',
                    *preview, '--user', 'qa', '--pages', 'nested', 'submit', '--widths',
                    '320', '390', '768', '1360', '--strict', '--label', 'r69-publish', '--no-screens'],
                   cwd=portal.root, timeout=140, check=True)
    check_runtime()


if __name__ == '__main__':
    portal.require(len(sys.argv) == 2 and sys.argv[1] in ('--check', '--verify', '--release'), 'mode')
    portal.require(portal.services.k('config', 'current-context') == 'kubernetes-admin@lab-gpu-cloud', 'context')
    check_runtime()
    if sys.argv[1] != '--verify':
        subprocess.run(['node', portal.root / 'scripts/review/r68/layout.cjs', dist],
                       cwd=portal.root, check=True, timeout=45)
        verify('--preview', dist)
    portal.publish(dist, revision, digest, 'r69', prior, verify, sys.argv[1])

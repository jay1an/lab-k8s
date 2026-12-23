"""R71 portal release. Use build, check, release and verify in that order.

Rollback changes the live entry and manifest only. Both generations of JS
remain readable until their tabs are closed. It never touches a workspace.
"""
import argparse
import fcntl
import os
from pathlib import Path
import subprocess
import sys

OPS = Path(__file__).resolve().parents[1]
ROOT = OPS.parents[1]
WORK = ROOT / 'target/r71'
sys.path[:0] = [str(OPS), str(OPS / 'r71')]
import portal_assets
import portal_build
from release_bundle import context, k, require

REVISION = '0c5f38fe7f605b6a174c34f1b849c29d05bdf24a'
DIGEST = 'manifest:bc8c67a1ae44d381b23feae95137d8dcacb7bab2a5d0fc5dbaae8bccf710e894'
PRIOR = 'portal-r69-993ac4d25888'
DIST = ROOT / 'target/portal-builds' / REVISION / 'dist'


def candidate():
    if not DIST.exists():
        portal_build.build(REVISION, DIST, expected=DIGEST)
    files = portal_assets.build(DIST, REVISION, DIGEST)
    print('PASS verified release manifest', REVISION[:12], len(files), 'files')


def browser(user, pages, *, preview=False):
    cmd = [sys.executable, '-IBu', ROOT / 'scripts/review/r59/portal.py',
           '--user', user, '--widths', '390', '1360', '--pages', *pages.split(),
           '--strict', '--no-screens', '--label', 'r71-verify-' + user]
    if preview:
        cmd.extend(['--preview', DIST])
    if user == 'admin':
        cmd.append('--dark')
    subprocess.run(cmd, cwd=ROOT, check=True, timeout=230)


def verify_routes(*, preview=False):
    browser('qa', 'home new training nested submit taskapply env storage', preview=preview)
    browser('admin', 'users versions', preview=preview)


def before_release():
    # The matching feature flags and Cloud folder contract must already be in place.
    import backend
    require(backend.STATES[backend.step(backend.both())].enrollment, 'verify R71 backend prerequisites')
    subprocess.run([sys.executable, '-IBu', OPS / 'r71/cloud_picker.py', 'verify'],
                   cwd=ROOT, check=True, timeout=130)
    subprocess.run(['node', ROOT / 'scripts/review/r71/onboarding.cjs', DIST, WORK / 'portal-trial'],
                   cwd=ROOT, check=True, timeout=90)
    verify_routes(preview=True)


def run(action):
    candidate()
    if action == 'build':
        return
    require(k('config', 'current-context') == context, 'unexpected context')
    if action in ('check', 'release'):
        before_release()
    check = verify_routes
    if action in ('check-rollback', 'rollback'):
        def check():
            browser('qa', 'home new training submit storage')
    portal_assets.publish(DIST, REVISION, DIGEST, 'r71', PRIOR, check, '--' + action)
    print('PASS portal', action)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'check', 'release', 'verify', 'check-rollback', 'rollback'))
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    with (WORK / 'backend.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(args.action)

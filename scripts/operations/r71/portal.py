"""Portal release. Use build, check, release and verify in that order.

Rollback changes the live entry and manifest only. Both generations of JS
remain readable until their tabs are closed. It never touches a workspace.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys

OPS = Path(__file__).resolve().parents[1]
ROOT = OPS.parents[1]
WORK = ROOT / 'target/r71'
sys.path[:0] = [str(OPS), str(OPS / 'r71')]
import portal_assets
from maintenance_lock import maintenance
import portal_build
from release_bundle import context, k, require
from r71.versions import CURRENT, PORTAL_DIGEST as DIGEST, PORTAL_PREVIOUS as PRIOR, PORTAL_REVISION as REVISION, PORTAL_SERIES

DIST = ROOT / 'target/portal-builds' / REVISION / 'dist'


def candidate():
    if not DIST.exists():
        portal_build.build(REVISION, DIST, expected=DIGEST)
    files = portal_assets.build(DIST, REVISION, DIGEST)
    print('PASS verified release manifest', REVISION[:12], len(files), 'files')


def browser(user, pages, *, preview=False):
    cmd = [sys.executable, '-IBu', ROOT / 'scripts/review/r59/portal.py',
           '--user', user, '--widths', '390', '1360', '--pages', *pages.split(),
           '--strict', '--no-screens', '--label', PORTAL_SERIES + '-verify-' + user]
    if preview:
        cmd.extend(['--preview', DIST])
    if {'ddpform', 'example'}.intersection(pages.split()):
        cmd.extend(['--example-revision', REVISION])
    if user == 'admin':
        cmd.append('--dark')
    subprocess.run(cmd, cwd=ROOT, check=True, timeout=230)


def verify_routes(*, preview=False):
    browser('qa', 'home credits work new gpuform training nested submit ddpform draft taskchoose taskapply components storage backup example download', preview=preview)
    browser('admin', 'users members templates gpuusage versions grantadmin', preview=preview)


def before_release():
    # The matching feature flags and Cloud folder contract must already be in place.
    from r71 import service_compatibility, service_state
    state = service_state.installed()
    require(state == CURRENT and state.resource_templates and state.gpu_history and state.project_volumes,
            'verify the matching account, project and training services before release')
    service_compatibility.verify_requests(k)
    service_compatibility.verify_member_schema(k)
    service_compatibility.verify_resources(k, state.resource_schema)
    subprocess.run([sys.executable, '-IBu', OPS / 'r79/consumer.py', 'verify'], cwd=ROOT, check=True, timeout=90)
    subprocess.run(['node', ROOT / 'scripts/review/r79/ui.cjs', DIST, WORK/'services-trial'], cwd=ROOT,
                   check=True, timeout=90)
    subprocess.run(['node', ROOT / 'scripts/review/r77/ui.cjs', DIST, WORK/'member-trial'], cwd=ROOT,
                   check=True, timeout=90)
    subprocess.run([sys.executable, '-IBu', OPS / 'cloud_release.py', 'verify'],
                   cwd=ROOT, check=True, timeout=130)
    for scenario in ('onboarding', 'workspace'):
        subprocess.run(['node', ROOT / f'scripts/review/r71/{scenario}.cjs', DIST, WORK / 'portal-trial'],
                       cwd=ROOT, check=True, timeout=90)
    for scenario in ('task-actions', 'task-history', 'task-resume', 'resource-templates', 'gpu-overview'):
        subprocess.run(['node', ROOT / f'scripts/review/local/browser/{scenario}.cjs', DIST, WORK / 'portal-trial'],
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
    portal_assets.publish(DIST, REVISION, DIGEST, PORTAL_SERIES, PRIOR, check, '--' + action)
    print('PASS portal', action)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'check', 'release', 'verify', 'check-rollback', 'rollback'))
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    with maintenance(WORK / 'backend.lock'):
        run(args.action)

"""Ordered, reversible release of student enrollment and GPU training.

Only adjacent steps are allowed. Disable the admission flag before reverting
the Policy binary, and wait for all training to drain before either downgrade.
No change to account scopes, existing Pod images, limits or disk sizes.
"""

import argparse
import copy
import os
import subprocess
import sys
from pathlib import Path

OPS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(OPS / 'r71'), str(OPS)]

from maintenance_lock import maintenance
from r71 import dispatch_guard, migrations, rollout_tools, template_changes
from r71 import service_compatibility as compatibility
from r71.account_checks import verify_api
from r71.cluster_checks import bindings, preflight
from r71.migrations import verify
from r71.rollout_tools import DIRECTORY
from r71.service_state import NAMESPACES as ns
from r71.service_state import both, step
from r71.versions import STATES, transition
from release_bundle import k, require
from release_inventory import install_program


def run(action, target):
    svc = rollout_tools.services()
    baseline = preflight()
    templates = both()
    start = step(templates)
    print('Current release step', start)
    if action == 'verify':
        require(not target or target == start, 'unexpected release')
        return verify(start, baseline)
    require(target, 'specify the intended step')
    if target == start:
        return verify(start, baseline)
    app = transition(start, target)
    old = templates[app]
    left, right = STATES[start], STATES[target]
    migrations.prerequisites(templates, left, right, action)
    previous, upcoming = left.binary(app), right.binary(app)
    changing_flag = previous == upcoming
    dry = action == 'check'
    if changing_flag:
        new = copy.deepcopy(old)
    else:
        bundle, actual, new, installed = svc.prepare(
            app, upcoming.source, previous=previous.digest, digest=upcoming.digest, configure_legacy=False
        )
        require(
            old == actual
            and installed == previous.digest
            and old['spec']['containers'] == new['spec']['containers'],
            'environment or service drift',
        )
    template_changes.apply(new, app, left, right, svc.members)
    migrations.verify_member_directory(left, right, action)
    require(step({**templates, app: new}) == target, 'candidate does not match target')
    if not changing_flag:
        install_program(k, bundle, dry=dry)

    expected = migrations.expected_bindings(baseline, left, right)

    def check():
        verify(target, expected)

    svc.deploy(ns[app], app, old, new, check, dry=True)
    if dry:
        return
    if not changing_flag:
        svc.smoke(app, bundle, new)
    if action == 'stage':
        migrations.check_consumer(right, 'stage')
        return
    if not changing_flag:
        subprocess.run([sys.executable, '-IB', OPS / 'platform-backup/check.py'], check=True, timeout=100)
    svc.gateway_ready(left.api.digest)
    svc.runtime_health(left.controller.digest)
    # Turning admission off never changes how accepted tasks are served.
    if not (
        changing_flag
        and (
            left.enabled > right.enabled
            or left.enrollment > right.enrollment
            or left.hardware > right.hardware
        )
    ):
        verify_api(
            left,
            idle=True,
            check_accounts=right.enrollment,
            leaving_members=left.members and not right.members,
            leaving_services=left.services and not right.services,
        )
    with dispatch_guard.for_switch(left, right) as confirm:
        # An earlier dispatch has committed or prevented acquisition. Read
        # the busy state again before changing the embedded launch command.
        compatibility.check_move(k, left, right)
        require(templates == both() and bindings() == baseline, 'concurrent change')
        confirm()

        def before_rollback():
            compatibility.check_move(k, right, left)
            confirm()

        svc.deploy(ns[app], app, old, new, check, before_rollback=before_rollback)
    print('PASS release', start, '->', target)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'stage', 'release', 'verify'))
    parser.add_argument('target', nargs='?', choices=list(STATES))
    args = parser.parse_args()
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    with maintenance(DIRECTORY / 'backend.lock'):
        run(args.action, args.target)

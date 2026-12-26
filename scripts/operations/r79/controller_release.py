"""Publisher-side approval of a controller for the frozen student worker.

Only the control host needs Git. An upgrade checks the two released source
trees before staging, and the installed receipt again before traffic moves.
"""

import subprocess

import controller_contract as contract
import worker_package as package
from r71.versions import STATES


def controller(digest):
    versions = {
        state.controller
        for state in STATES.values()
        if state.controller.digest == digest and state.project_volumes and state.per_task_training
    }
    package.require(len(versions) == 1, 'unapproved student Runtime')
    return versions.pop()


def deployed():
    from student_control import LAB, get

    app = get('deployment', 'lab-runtime', 'lab-runtime-system')
    return controller(app['spec']['template']['metadata']['annotations'][LAB + 'binary-sha256'])


def pinned_manifest(pin):
    def read(path):
        return subprocess.check_output(
            ['git', 'cat-file', 'blob', pin.source + ':' + str(path)], cwd=package.CONTROL, timeout=10
        )

    return contract.manifest(read, pin.digest)


def reconcile(pair, digest, action):
    """Check cannot write. Stage may add an exact receipt. Never update in place."""
    package.require(package.ROOT == package.CONTROL, 'release from control-01')
    package.require(action in ('check', 'stage', 'verify'), 'unknown Runtime approval action')
    revision, checksum = pair
    pin = controller(digest)
    release = package.mount(revision)
    package.validate_inventory(release, checksum)
    package.require(
        (release / package.WORKER.with_name('controller_contract.py')).is_file(),
        'update the student services worker before upgrading Runtime',
    )
    wanted = pinned_manifest(pin)
    actual = contract.manifest(lambda f: (release / f).read_bytes(), digest)
    package.require(wanted == actual, 'compare the frozen DAV files against the candidate Runtime')
    if action == 'stage':
        contract.install(release, package.STATE, wanted)
    if action != 'check':
        contract.verify(release, package.STATE, digest)
    print('PASS student DAV contract', action, revision[:12], digest[:12])

"""Release the signed-in Cloud applications together, keeping the previous trees.

Use inspect, preview, stage, release, verify. Preview signs in but only opens
an empty editor. Release and restore require a quiet window on the existing Pod.
"""

import argparse
import base64
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import time

OPS = Path(__file__).resolve().parent
sys.path.insert(0, str(OPS))
from r71.cloud_picker import check_dialog, check_roles, cloud, require
from maintenance_lock import maintenance
from r71.versions import CLOUD_BASE, CLOUD_TARGET, STUDENT_INVENTORY, STUDENT_OPERATOR
from r76.cloud_app import CHANGES, LOCK, check_views, php

DAV = replace(CHANGES['views'], before=CLOUD_BASE, after=CLOUD_TARGET)
PREFIXES = {name: app[0] for name, app in cloud.apps.items()} | {DAV.app: DAV.path}
DELTA = {
    DAV.app: set(),
    'lab_library': set(),
    'lab_papers': {
        'js/r46/draft.js',
        'js/r46/editor.js',
        'js/r46/views.js',
        'js/r46/workspace.js',
        'lib/Identity/Directory.php',
        'lib/Controller/ReviewsPapers.php',
        'lib/Controller/V2Controller.php',
    },
    'portal_link': set(),
}
QUIET = 75
MODES = ('inspect', 'preview', 'stage', 'release', 'installed', 'verify', 'restore')


def plan():
    payload = {}
    require(PREFIXES.keys() == DELTA.keys(), 'application list changed')
    for app, prefix in PREFIXES.items():
        old, new = (cloud.tree(revision, prefix) for revision in (CLOUD_BASE, CLOUD_TARGET))
        if app == 'lab_library':
            # Preserve the two assets still referenced by pre-R59 pages.
            previous = cloud.tree(cloud.baseline, prefix)
            for file in cloud.legacy_static:
                require(file not in old and file not in new, 'legacy asset conflict')
                old[file] = new[file] = previous[file]
        changes = {
            name: base64.b64encode(body).decode('ascii')
            for name, body in new.items()
            if old.get(name) != body
        }
        require(
            old and old.keys() <= new.keys() and changes.keys() == DELTA[app],
            'unexpected application change in ' + app,
        )
        payload[app] = [cloud.digests(old), cloud.digests(new), changes]
    return json.dumps(payload).encode()


def preview(payload):
    for name, encoded in json.loads(payload)['lab_papers'][2].items():
        require(
            (cloud.root / PREFIXES['lab_papers'] / name).read_bytes() == base64.b64decode(encoded),
            'preview source differs from target',
        )
    check_roles(advisees=True, projects=True)
    check_dialog(preview=True)


# Logs contain only HTTP status and method. Do not print them or inspect URLs.
# A completed request can keep an old PHP trait hot. A request still in flight
# may have no log line yet, so also check both server ports in the Pod.
CONNECTIONS = r"""
from pathlib import Path
seen = False
for path in map(Path, ('/proc/net/tcp','/proc/net/tcp6')):
    if path.exists():
        seen = True
        for line in path.read_text().splitlines()[1:]:
            fields = line.split()
            if int(fields[1].rsplit(':', 1)[1],16) in (8080, 8081) and fields[3] in ('01','03','08'):
                print("busy")
                raise SystemExit(0)
if not seen:
    raise RuntimeError("socket status unavailable")
print("idle")
"""


def quiet():
    current = subprocess.check_output(cloud.app + ['python3', '-IB', '-c', CONNECTIONS], timeout=10).strip()
    require(current in (b'busy', b'idle'), 'cannot inspect Cloud connections')
    if current == b'busy':
        return False
    activity = subprocess.check_output(
        cloud.k + ['logs', 'cloud-0', '-c', 'web', '--since=' + str(QUIET) + 's', '--tail=1'], timeout=10
    )
    return not activity.strip()


def drain():
    require(
        php(r"""
        if (!defined('CURLOPT_CAINFO_BLOB') || !ini_get('opcache.validate_timestamps')
              || (int)ini_get('opcache.revalidate_freq') > 60 || ini_get('opcache.preload')) exit(25);
        echo 'OK';
    """)
        == 'OK',
        'Cloud PHP requirements changed',
    )
    print('Waiting up to', QUIET + 10, 'seconds for idle Cloud sockets and access log')
    deadline = time.monotonic() + QUIET + 10
    while not quiet():
        require(time.monotonic() < deadline, 'Cloud is busy, retry in a quiet window')
        time.sleep(5)
    print('PASS Cloud idle beyond the PHP revalidation interval')


def check_restore_compatibility(pair, state, db):
    # Both trees support independent projects and graduation. The previous
    # paper directory does not distinguish a new handle from a real name.
    require(pair == (STUDENT_OPERATOR, STUDENT_INVENTORY), 'unexpected student service')
    require(
        state.managed_gpu_access and not state.member_names, 'restore the pre-name account API before Cloud'
    )
    if db['version'] not in (42, 43) or db['has_handles'] is not False:
        raise RuntimeError('keep the new paper directory for accounts without names')


def can_restore():
    from policy_summary import read
    from r71 import backend
    from r79 import consumer

    status = read(
        backend.k,
        """
        SELECT json_build_object(
            'version', (SELECT max(version) FROM schema_migrations),
            'has_handles', EXISTS (SELECT FROM member_registrations WHERE btrim(display_name) = '')
        );
    """,
    )
    check_restore_compatibility(
        consumer.installed(consumer.read_cron()), backend.STATES[backend.step(backend.both())], status
    )


def verify_web(revision):
    cloud.inventory()
    check_views(DAV, False)
    check_roles(advisees=True, projects=True)
    check_dialog(revision=revision)
    subprocess.run([sys.executable, '-IBu', OPS / 'labctl.py', 'dav'], check=True, timeout=90)


def run(mode):
    require(mode in MODES, 'unknown action')
    pod = cloud.current()
    payload = plan()

    def same():
        require(cloud.current() == pod, 'Cloud Pod changed, inspect before continuing')

    def apply(phase):
        same()
        cloud.apply(phase, payload, revision=CLOUD_TARGET)

    def restore():
        drain()
        can_restore()
        apply('restore')
        apply('inspect')
        verify_web(CLOUD_BASE)

    def verify():
        apply('verify')
        verify_web(CLOUD_TARGET)
        apply('verify')

    if mode == 'inspect':
        apply('inspect')
    elif mode == 'preview':
        apply('inspect')
        preview(payload)
    elif mode == 'installed':
        # Read-only companion check for the account release. No browser session.
        apply('verify')
    elif mode == 'verify':
        verify()
    elif mode == 'restore':
        restore()
    elif mode in ('stage', 'release'):
        apply('stage')
        check_views(DAV, bool(DELTA[DAV.app]))
        if mode == 'release':
            # Exercise the complete verification path on the prior apps
            # before the first exchange. Both versions support these checks.
            can_restore()
            verify_web(CLOUD_BASE)
            drain()
            can_restore()
            try:
                apply('switch')
                verify()
            except BaseException:
                # Never exchange a different instance or an in-use provider.
                restore()
                raise
    same()
    print('PASS Cloud', mode, 'same instance')


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=MODES)
    args = parser.parse_args()
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    # Backend and portal releases already hold backend.lock during their
    # read-only Cloud checks. Only mutating exchanges need both locks.
    locks = (LOCK, LOCK.with_name('backend.lock')) if args.mode in ('release', 'restore') else (LOCK,)
    with maintenance(*locks):
        run(args.mode)

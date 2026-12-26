"""Release the signed-in Cloud applications together, keeping the previous trees.

Use inspect, preview, stage, release, verify. Preview signs in but only opens
an empty editor. Release and restore require a quiet window on the existing Pod.
"""

import argparse
import base64
from dataclasses import replace
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

OPS = Path(__file__).resolve().parent
sys.path.insert(0, str(OPS))
from r71.cloud_picker import check_dialog, check_roles, cloud, require
from r71.versions import CLOUD_BASE, CLOUD_TARGET, R79_OPERATOR
from r76.cloud_app import CHANGES, LOCK, check_views, php

DAV = replace(CHANGES['views'], before=CLOUD_BASE, after=CLOUD_TARGET)
PREFIXES = {name: app[0] for name, app in cloud.apps.items()} | {DAV.app: DAV.path}
DELTA = {
    DAV.app: {
        'lib/Http/ScopedClient.php',
        'lib/Mount/PersonalProvider.php',
        'lib/Scope/ProjectCredential.php',
        'lib/Scope/ScopeStore.php',
        'lib/Storage/ExchangeDAV.php',
    },
    'lab_library': set(),
    'lab_papers': {
        'css/r46/workspace.css',
        *(
            'js/r46/' + module + '.js'
            for module in (
                'checksum',
                'dav',
                'dialogs',
                'directory',
                'draft',
                'editor',
                'exports',
                'imports',
                'journal',
                'materials',
                'paper',
                'review',
                'revisions',
                'selection',
                'submission',
                'transfer',
                'uploads',
                'views',
                'workspace',
            )
        ),
        *(
            'lib/Controller/' + name + '.php'
            for name in (
                'ExportsPapers',
                'ManagesMaterials',
                'ManagesUploads',
                'ReadsPapers',
                'ReviewsPapers',
                'V2Controller',
            )
        ),
        'lib/Workflow/ArchiveState.php',
        'lib/Workflow/GraduationGate.php',
        'lib/Workflow/UploadStore.php',
    },
    'portal_link': {
        'js/r71/picker.js',
        'lib/Controller/PickerController.php',
        'lib/Service/ExperimentFolders.php',
        'templates/picker.php',
    },
}
QUIET = 75
MODES = ('inspect', 'preview', 'stage', 'release', 'verify', 'restore')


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
    check_dialog(preview=True)


# Logs contain only HTTP status and method. Do not print them or inspect URLs.
# A completed request can keep an old PHP trait hot. A request still in flight
# may have no log line yet, so also check both server ports in the Pod.
CONNECTIONS = r"""
from pathlib import Path
for path in map(Path, ('/proc/net/tcp','/proc/net/tcp6')):
    if path.exists():
        for line in path.read_text().splitlines()[1:]:
            fields = line.split()
            if int(fields[1].rsplit(':', 1)[1],16) in (8080, 8081) and fields[3] in ('01','03','08'):
                raise SystemExit(1)
"""


def quiet():
    current = subprocess.run(cloud.app + ['python3', '-IB', '-c', CONNECTIONS], timeout=10)
    require(current.returncode in (0, 1), 'cannot inspect Cloud connections')
    activity = subprocess.check_output(
        cloud.k + ['logs', 'cloud-0', '-c', 'web', '--since=' + str(QUIET) + 's', '--tail=1'], timeout=10
    )
    return not activity.strip() and current.returncode == 0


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
    deadline = time.monotonic() + QUIET + 10
    while not quiet():
        require(time.monotonic() < deadline, 'Cloud is busy, retry in a quiet window')
        time.sleep(5)
    print('PASS Cloud idle beyond the PHP revalidation interval')


def can_restore():
    # The new consumer also requires the Cloud graduation lock.
    from r79 import consumer

    pair = consumer.installed(consumer.read_cron())
    require(pair and pair[0] == R79_OPERATOR, 'restore the previous student consumer before Cloud')
    # The previous provider serves combined drives. It cannot authenticate
    # independent project views or safely revoke their credentials.
    require(
        php(r"""
        require 'lib/base.php';
        $cfg = \OCP\Server::get(\OCP\IAppConfig::class);
        foreach ($cfg->getKeys('lab_exchange_dav') as $key) {
            if (str_starts_with($key, 'projects-')) exit(24);
        }
        echo 'OK';
    """)
        == 'OK',
        'keep current provider for independent project views',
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
    elif mode == 'verify':
        verify()
    elif mode == 'restore':
        restore()
    elif mode in ('stage', 'release'):
        apply('stage')
        check_views(DAV, True)
        if mode == 'release':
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
    with LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        run(args.mode)

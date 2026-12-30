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
    'portal_link': set(),
    'lab_papers': {
        'css/r46/workspace.css',
        'js/r46/activity.js',
        'js/r46/classification.js',
        'js/r46/decisions.js',
        'js/r46/dialogs.js',
        'js/r46/draft.js',
        'js/r46/editor.js',
        'js/r46/feedback.js',
        'js/r46/materials.js',
        'js/r46/paper.js',
        'js/r46/review.js',
        'js/r46/uploads.js',
        'js/r46/views.js',
        'js/r46/workspace.js',
        'lib/Controller/ExportsPapers.php',
        'lib/Controller/ManagesMaterials.php',
        'lib/Controller/ReadsPapers.php',
        'lib/Controller/ReviewsPapers.php',
        'lib/Controller/V2Controller.php',
        'lib/Workflow/PaperMetadata.php',
        'lib/Workflow/ReviewChanges.php',
        'lib/Workflow/VersionSnapshot.php',
    },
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
    for app, (_, _, changed) in json.loads(payload).items():
        for name, encoded in changed.items():
            require(
                (cloud.root / PREFIXES[app] / name).read_bytes() == base64.b64decode(encoded),
                'preview source differs from target',
            )
    check_roles(advisees=True, projects=True, enhanced=True)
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


def check_restore_compatibility(pair, state):
    # Both versions share the same directory and accept accounts
    # without a display name. Neither requires rolling back the account API.
    require(pair == (STUDENT_OPERATOR, STUDENT_INVENTORY), 'unexpected student service')
    require(state.member_names, 'incompatible account API')


def can_restore():
    from r71 import service_compatibility, service_state
    from release_bundle import k
    from r79 import consumer

    check_restore_compatibility(consumer.installed(consumer.read_cron()), service_state.installed())
    service_compatibility.verify_member_schema(k)
    # Let the current app finish an interrupted approval before swapping its program tree.
    # Do not expose names or read any papers during this check.
    require(
        php(r"""
            $queue = '/archive-store/nextcloud-data/lab_papers_v2/queue';
            if (is_dir($queue) && is_readable($queue) && glob($queue.'/*/.pending-v*', GLOB_ERR) === []) {
                echo 'CLEAR';
            }
        """) == 'CLEAR',
        'check pending paper handoffs before changing the installed version',
    )


def verify_paper_runtime(revision):
    """Read only configuration, runtime dependencies and directory access."""
    require(revision in (CLOUD_BASE, CLOUD_TARGET), 'unknown paper application')
    # Only the candidate can compute a review diff. Use a synthetic record so
    # verification never reads a student's decision, fields or materials.
    review_probe = r"""
        $sample += ['version'=>1, 'revision'=>2, 'history'=>[['action'=>'return','revision'=>2]]];
        $sample['reviewBaseline'] = \OCA\LabPapers\Workflow\ReviewChanges::capture($sample);
        $sample['notes'] = 'changed';
        $delta = \OCA\LabPapers\Workflow\ReviewChanges::sinceReturn($sample);
        if ($delta !== ['fields'=>['notes'], 'materials'=>[]]) exit(39);
    """ if revision == CLOUD_TARGET else ''
    result = php(
        r"""
        require 'lib/base.php';
        \OC_App::loadApps();
        $state = new \OCA\LabPapers\Workflow\ArchiveState(\OCP\Server::get(\OCP\IConfig::class));
        $base = '/archive-store/nextcloud-data/lab_papers_v2';
        if (!$state->v2On() || $state->root() !== $base || $state->queueRoot() !== $base.'/queue') exit(30);
        foreach ([$base, $base.'/queue'] as $path) {
            if (!is_dir($path) || !is_readable($path) || !is_writable($path)) exit(31);
        }
        $config = \OCP\Server::get(\OCP\IConfig::class);
        $value = static fn($key) => $config->getAppValue('lab_papers', 'v2_'.$key, '');
        foreach (['archive'=>'', 'receipt'=>'/receipts', 'failure'=>'/failures'] as $key=>$suffix) {
            $path = '/paper-archive-v2'.$suffix;
            if ($value($key.'_root') !== $path || !is_dir($path)
                 || !is_readable($path) || is_writable($path)) exit(32);
        }
        $worker = '/opt/lab-papers/paper_v2_runtime.py';
        if ($value('bundle_command') !== "/usr/bin/python3 -IB $worker bundle" || !is_readable($worker)
            || !is_executable('/usr/bin/python3') || !function_exists('exec')) exit(33);
        if (!class_exists('ZipArchive') || !class_exists('Normalizer') || !defined('MB_CASE_FOLD')
            || !function_exists('mb_convert_case') || !function_exists('fsync') || !function_exists('link')) exit(34);
        foreach (['ArchiveEvidence', 'ArchiveHandoff', 'ArchiveNumber', 'ExportJobs', 'MaterialPaths',
                  'PaperPackage', 'RecordFile', 'UploadBody', 'VersionSnapshot'] as $type) {
            if (!class_exists('OCA\\LabPapers\\Workflow\\'.$type)) exit(35);
        }
        if (!class_exists(\OCA\LabPapers\WorkspaceAssets::class)) exit(36);
        $sample = ['publicationStatus'=>'published','publishedAt'=>'2024-02-29','year'=>2026];
        $paper = \OCA\LabPapers\Workflow\PaperMetadata::view($sample);
        if ($paper['year'] !== 2024) exit(37);
        $sample['publicationStatus'] = 'planned';
        $paper = \OCA\LabPapers\Workflow\PaperMetadata::view($sample);
        if ($paper['year'] !== null || $paper['publishedAt'] !== null) exit(38);
    """ + review_probe + "echo 'OK';"
    )
    require(result == 'OK', 'paper workflow configuration changed')
    print('PASS paper runtime, writable queue, read-only archive, receipt and export paths')


def verify_web(revision):
    from lab_health import papers
    from lab_health.cluster import Cluster

    cloud.inventory()
    verify_paper_runtime(revision)
    pin = papers.deployed(Cluster())
    require(papers.mounted_files(php) == pin, 'mounted ZIP worker differs from the Cloud template')
    print('PASS read-only ZIP worker', pin[:12])
    check_views(DAV, False)
    check_roles(advisees=True, projects=True, enhanced=True)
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

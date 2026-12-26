"""Prepare the non-root student queue consumer from a specific Git revision.

The installed worker needs neither Git, Go, the development tree's imports nor
a copy of a student's or administrator's password. Only public assets are
bundled. The application state continues to live in target/r79-operator.
"""

import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
import operator_site
from training_scope import CA_PATH as PUBLIC_CA, CA_SHA

CONTROL = operator_site.control_root(ROOT)
STATE = CONTROL / operator_site.QUEUE
RELEASES = STATE / 'releases'
DIGEST = re.compile(r'[0-9a-f]{64}')
REVISION = re.compile(r'[0-9a-f]{40}')
WORKER = Path('scripts/operations/r79/worker.py')
LAUNCH = WORKER.with_name('consumer.py')
LAYOUT = Path('services/lab-runtime/internal/davrelease/release.json')
DAV = Path('target/r79-dav')
PROJECTS = LAYOUT.with_name('projects.json')
ASSETS = ((DAV, LAYOUT), (DAV.with_name('project-dav'), PROJECTS))
MANIFEST = 'files.json'
OPTIONS = Path('deploy/coder-candidate/r50/cloud/examples/options.production.json')
RBAC = Path('deploy/lab-runtime/r50-exchange-pilot/rbac.yaml')
# Include runtime dependencies by name. Do not ship historical conversion
# utilities, pilot fixtures, local acceptance helpers or unrelated PHP commands.
COMMON_FILES = (
    'operator_site.py',
    'member_contract.py',
    'coder_reader.py',
    'coder_maintenance.py',
    'training_scope.py',
    'release_bundle.py',
    'compute_fleet.py',
    'home_daily.py',
    'experiment_backup.py',
    'exchange_images.py',
    'dav_artifact.py',
    'dav_tls.py',
    'lab_health/__init__.py',
    'lab_health/dav.py',
    'dav_install_ca.php',
    'dav_probe_access.php',
    'dav_connections.php',
    'r76/views.php',
)
QUEUE_FILES = (
    'consumer.py',
    'controller_contract.py',
    'worker.py',
    'worker_package.py',
    'student_control.py',
    'student_access.py',
    'student_identity.py',
    'student_training.py',
    'student_cloud.py',
    'students.php',
    'student_objects.py',
    'student_disks.py',
    'student_bootstrap.py',
    'student_mounts.py',
    'student_projects.py',
    'experiment_dav.py',
    'experiment_cloud.py',
    'dav_rotation.py',
)
SOURCE = (
    'services/training-hardware/fleet.json',
    'services/lab-policy/internal/model/student_access.json',
    *('scripts/operations/' + f for f in COMMON_FILES),
    *('scripts/operations/r79/' + f for f in QUEUE_FILES),
    *(
        'deploy/coder-candidate/r50/cloud/tools/' + f + '.py'
        for f in ('exchange_ctl', 'mount_binding', 'nextcloud_external')
    ),
    *(
        'deploy/platform/exchange_longhorn/' + f + '.py'
        for f in ('__init__', 'bootstrap', 'contract', 'verify')
    ),
    str(PUBLIC_CA),
    str(RBAC),
    str(LAYOUT),
    str(PROJECTS),
    str(OPTIONS),
)


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sha(body):
    return hashlib.sha256(body).hexdigest()


def private(path):
    info = path.lstat()
    require(
        info.st_uid == os.getuid()
        and not info.st_mode & 0o077
        and (not stat.S_ISREG(info.st_mode) or info.st_nlink == 1)
        and (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)),
        'unexpected operator file permissions',
    )


def mount(revision):
    require(REVISION.fullmatch(revision), 'expected full commit ID')
    return RELEASES / revision


def environment():
    account = operator_site.local_user()
    return dict(
        HOME=account.pw_dir,
        USER=account.pw_name,
        LOGNAME=account.pw_name,
        PATH='/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin',
        LANG='C.UTF-8',
        LC_ALL='C.UTF-8',
    )


def distribution(revision):
    """Read only tracked operator sources. No checkout, student fixtures or generated state."""
    require(ROOT == CONTROL and REVISION.fullmatch(revision), 'invalid package request')
    raw = subprocess.check_output(
        ['git', 'archive', '--format=tar', revision, *SOURCE], cwd=CONTROL, timeout=60
    )
    result = {}
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for member in archive:
            if member.isdir():
                continue
            path = Path(member.name)
            require(
                member.isfile()
                and not path.is_absolute()
                and '..' not in path.parts
                and str(path) == member.name
                and path not in result,
                'unexpected git archive entry',
            )
            result[path] = archive.extractfile(member).read()
    require(set(map(Path, SOURCE)) == result.keys(), 'incomplete worker archive')
    return result


def check_plan(root, ctl):
    """Exercise first-time disk rendering inside the release, without cluster calls."""
    owner = '00000000-0000-4000-8000-000000000001'
    volume = '00000000-0000-4000-8000-000000000002'
    binding = dict(
        storage_id='1' * 32,
        coder_uuid=owner,
        nc_uid='a' * 64,
        posix_uid=31011,
        enabled=True,
        generation=1,
    )
    namespace = 'coder-u-' + owner
    exchange = dict(
        storage_id=binding['storage_id'],
        claim='exchange-' + binding['storage_id'],
        posix_uid=binding['posix_uid'],
        capacity_bytes=10 << 30,
        generation=1,
        phase='ready',
        pvc_uid=volume,
        volume_handle='pvc-' + volume,
    )
    with tempfile.TemporaryDirectory(prefix='student-plan-') as temp:
        folder = Path(temp)
        record, expected, output = folder / 'ready.json', folder / 'expected.json', folder / 'dav'
        common = dict(binding=binding, namespace=namespace)
        record.write_text(json.dumps(dict(**common, ready=dict(exchange=exchange))))
        expected.write_text(json.dumps(dict(**common, exchange=exchange)))
        ctl.render_single(record, expected, root / OPTIONS, output)
        require(ctl.verify_single(output, record, expected)['ok'], 'packaged disk plan failed')


def inventory(folder):
    files = {}
    for entry in folder.rglob('*'):
        private(entry)
        if entry.is_file() and entry != folder / MANIFEST:
            files[str(entry.relative_to(folder))] = sha(entry.read_bytes())
    return json.dumps(files, sort_keys=True, separators=(',', ':')).encode()


def validate_inventory(release, expected):
    """Verify every file against the pinned installation, independent of the release layout."""
    private(release)
    manifest = release / MANIFEST
    private(manifest)
    require(
        sha(manifest.read_bytes()) == expected and inventory(release) == manifest.read_bytes(),
        'operator package changed',
    )


def validate(release, expected):
    validate_inventory(release, expected)
    require(
        sha((release / PUBLIC_CA).read_bytes()) == CA_SHA
        and all(
            sha((release / binary).read_bytes()) == json.loads((release / pin).read_bytes())['digest']
            for binary, pin in ASSETS
        ),
        'unexpected package assets',
    )


def materialize(revision):
    code = distribution(revision)
    ca = code[PUBLIC_CA]
    require(sha(ca) == CA_SHA and b'PRIVATE' not in ca, 'unexpected package CA')
    sys.path.insert(0, str(HERE.parent))
    import dav_artifact

    for binary, pin in ASSETS:
        layout = json.loads(code[pin])
        asset = dav_artifact.build(layout['source'], CONTROL)
        dav_artifact.checked_bundle('local-check', asset, layout)
        code[binary] = asset
    return code


def prepare(revision):
    return assemble(mount(revision), materialize(revision))


def assemble(destination, code):
    releases = destination.parent
    releases.mkdir(mode=0o700, exist_ok=True)
    private(releases)
    with tempfile.TemporaryDirectory(dir=releases, prefix='.stage-') as path:
        staging = Path(path) / 'app'
        for name, body in code.items():
            output = staging / name
            output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with output.open('xb') as file:
                file.write(body)
        body = inventory(staging)
        (staging / MANIFEST).write_bytes(body)
        if not destination.exists():
            staging.rename(destination)
    validate(destination, sha(body))
    return sha(body)

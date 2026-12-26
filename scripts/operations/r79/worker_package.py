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

CONTROL = Path('/home/jay1an/coder/development')
STATE = CONTROL / 'target/r79-operator'
RELEASES = STATE / 'releases'
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DIGEST = re.compile(r'[0-9a-f]{64}')
REVISION = re.compile(r'[0-9a-f]{40}')
WORKER = Path('scripts/operations/r79/worker.py')
LAUNCH = WORKER.with_name('consumer.py')
LAYOUT = Path('services/lab-runtime/internal/davrelease/release.json')
PUBLIC_CA = Path('target/r54/index.crt')
DAV = Path('target/r79-dav')
PROJECTS = LAYOUT.with_name('projects.json')
ASSETS = ((DAV, LAYOUT), (DAV.with_name('project-dav'), PROJECTS))
CA_SHA = '83e417b355d42d7ab48d6cc33582bf7ba2af0b65ec3ac2fc73d313188cce80d4'
MANIFEST = 'files.json'
OPTIONS = Path('deploy/coder-candidate/r50/cloud/examples/options.production.json')
BOOTSTRAP = Path('deploy/platform/exchange_longhorn/tests/bootstrap-pod.example.json')
SOURCE = (
    'scripts/operations',
    'deploy/coder-candidate/r50/cloud/tools',
    'deploy/coder-candidate/platform/cpu-pilot/trial_support.py',
    'deploy/coder-candidate/platform/r14/control_ops.py',
    'deploy/lab-runtime/r50-exchange-pilot',
    'deploy/platform/exchange_longhorn',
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
        and (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)),
        'unexpected operator file permissions',
    )


def mount(revision):
    require(REVISION.fullmatch(revision), 'expected full commit ID')
    return RELEASES / revision


def environment():
    return dict(
        HOME=str(CONTROL.parents[1]),
        USER='jay1an',
        LOGNAME='jay1an',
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
            if str(path).startswith('scripts/operations/') and path.suffix not in ('.php', '.py'):
                continue
            result[path] = archive.extractfile(member).read()
    require({LAUNCH, WORKER, LAYOUT, PROJECTS, OPTIONS, BOOTSTRAP} <= result.keys(), 'incomplete worker archive')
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
    pod = json.loads((root / BOOTSTRAP).read_bytes())['pod']
    require(pod['kind'] == 'Pod' and pod['metadata']['namespace'] == namespace, 'invalid bootstrap pod')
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


def validate(release, expected):
    private(release)
    manifest = release / MANIFEST
    private(manifest)
    require(
        sha(manifest.read_bytes()) == expected and inventory(release) == manifest.read_bytes(),
        'operator package changed',
    )
    require(
        sha((release / PUBLIC_CA).read_bytes()) == CA_SHA
        and all(sha((release / binary).read_bytes()) == json.loads((release / pin).read_bytes())['digest']
                for binary, pin in ASSETS),
        'unexpected package assets',
    )


def materialize(revision):
    code = distribution(revision)
    ca = (CONTROL / PUBLIC_CA).read_bytes()
    require(sha(ca) == CA_SHA and b'PRIVATE' not in ca, 'unexpected package CA')
    code[PUBLIC_CA] = ca
    sys.path.insert(0, str(HERE.parent))
    import dav_artifact

    for binary, pin in ASSETS:
        layout = json.loads(code[pin])
        asset = dav_artifact.build(layout['source'], CONTROL)
        dav_artifact.checked_bundle('local-check', asset, layout)
        code[binary] = asset
    return code


def prepare(revision):
    destination = mount(revision)
    RELEASES.mkdir(mode=0o700, exist_ok=True)
    private(RELEASES)
    code = materialize(revision)
    with tempfile.TemporaryDirectory(dir=RELEASES, prefix='.stage-') as path:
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

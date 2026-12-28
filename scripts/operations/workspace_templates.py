"""Build the active Coder runtime from tracked sources only.

check, build and preview are offline. verify also compares the two currently selected
Coder archives and their deployment settings with Policy. Never publishes.
"""

import argparse
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import tempfile

from jinja2 import Environment, FileSystemLoader, StrictUndefined

OPS = Path(__file__).resolve().parent
sys.path.insert(0, str(OPS))
from release_bundle import context, k, require
import workspace_release
from training_scope import CA, CA_SHA
from workspace_catalog import PROFILES
from r71.versions import R79_ARCHIVES, TEMPLATES


DEPLOY = OPS.parents[1] / 'deploy'
SOURCE = DEPLOY / 'workspace-templates'
AGENT = DEPLOY / 'coder-pilot/workspace/scripts'
ENV = DEPLOY / 'workspace-images/student-env'
PARTS = ('inputs', 'parameters', 'agent', 'admission', 'pod')
SCRIPTS = (
    AGENT / 'ensure-dev.sh',
    AGENT / 'ensure_cli_path.py',
    AGENT / 'personal_disk_usage.sh',
    AGENT / 'workspace-monitor.py',
    AGENT / 'workspace-status.py',
    ENV / 'lab_train.py',
    ENV / 'student_env.py',
)


def digest(data):
    return sha256(data).hexdigest()


def render(name):
    env = Environment(
        loader=FileSystemLoader(SOURCE),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
    )
    certificate = CA.read_bytes()
    require(digest(certificate) == CA_SHA, 'Python index certificate changed')
    context = {
        'gpu': PROFILES[name]['pool'] == 'gpu-standard',
        'index_certificate': b64encode(certificate).decode('ascii'),
    }
    return '\n'.join(env.get_template(part + '.tf.j2').render(context) for part in PARTS).encode()


def runtime_files(name, *, review=False):
    """An immutable release includes every file Terraform reads from its module."""
    versions = json.loads((SOURCE / 'release.json').read_bytes())
    require(versions['main'].keys() == TEMPLATES.keys() == PROFILES.keys(), 'unknown workspace template')
    main = render(name)
    scripts = {path.name: path.read_bytes() for path in SCRIPTS}
    referenced = set(re.findall(rb'\$\{path\.module\}/scripts/([^"]+)"', main))
    require(referenced == {n.encode() for n in scripts}, 'script inventory changed')
    if not review:
        require(digest(main) == versions['main'][name], 'unreviewed main.tf for ' + name)
        require({n: digest(v) for n, v in scripts.items()} == versions['scripts'], 'workspace script changed')
    return {'main.tf': main, **{'scripts/' + key: value for key, value in scripts.items()}}


def verify_original(name, original):
    """Bind effective bytes to a known R79 tar, without extracting any members."""
    require(digest(original) == R79_ARCHIVES[name], 'unknown original archive')
    expected = runtime_files(name)
    with tarfile.open(fileobj=BytesIO(original), mode='r:') as src:
        names = src.getnames()
        for path, data in expected.items():
            require(names.count(path) == 1 and src.getmember(path).isfile(), 'missing or duplicate ' + path)
            require(src.extractfile(path).read() == data, 'different runtime content in ' + path)
        for path in names:
            if '/' not in path and path.endswith(('.tf', '.tf.json', '.auto.tfvars', '.auto.tfvars.json')):
                require(path == 'main.tf', 'extra Terraform source')
        require(not {'terraform.tfvars', 'terraform.tfvars.json'}.intersection(names), 'unexpected variable file')


def archive(files):
    """Stable names, ownership, modes and timestamps. No historic test projects."""
    output = BytesIO()
    with tarfile.open(fileobj=output, mode='w', format=tarfile.USTAR_FORMAT) as dest:
        for path, data in sorted(files.items()):
            member = tarfile.TarInfo(path)
            member.size = len(data)
            member.mode = 0o644
            dest.addfile(member, BytesIO(data))
    return output.getvalue()


def preview(output):
    """Write editable review trees without changing the pins or producing a release."""
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name in TEMPLATES:
        for filename, body in runtime_files(name, review=True).items():
            path = output / name / filename
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.write_bytes(body)
            print(digest(body), name + '/' + filename)


def build(output=None):
    workspace_release.settings()
    packages = {}
    for name in TEMPLATES:
        files = runtime_files(name)
        packages[name] = archive(files)
        print('PASS', name, len(files), 'runtime files, package SHA-256', digest(packages[name]))
    if output is not None:
        require(not os.path.lexists(output), 'choose a new output directory')
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as directory:
            staged = Path(directory) / 'packages'
            staged.mkdir(mode=0o700)
            for name, data in packages.items():
                (staged / (name + '.tar')).write_bytes(data)
            staged.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'build', 'preview', 'verify'])
    parser.add_argument('--output', type=Path, help='new directory for generated sources or runtime packages')
    args = parser.parse_args()
    if (args.action in ('build', 'preview')) != (args.output is not None):
        parser.error('build and preview require --output, check and verify take no output path')
    os.umask(0o077)
    if args.action == 'preview':
        return preview(args.output)
    build(args.output)
    if args.action == 'verify':
        require(k('config', 'current-context') == context, 'unexpected Kubernetes context')
        count = workspace_release.verify(k)
        print('PASS Coder CPU/GPU archive IDs, settings and Policy public grants, matched owners', count)


if __name__ == '__main__':
    main()

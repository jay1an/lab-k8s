"""Deterministic transform of the two verified R58 Coder archives.

Python activation follows the admitted Home. The separate exchange, public
volume, GPU and training scopes are not derived from a username or UID range.
"""
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile

ROOT = Path(__file__).resolve().parents[3]
CLI = ROOT / 'deploy/workspace-images/student-env/lab_train.py'
CLI_DIGEST = 'fc2624fdd196a724a626e0c33990cd6eb289463b3bb45b8b7de290b148a5bcde'
OLD_CLI_DIGEST = '7c0fd6da07b2d3ccca90d8dca5faf6747c97edc2dfa4401e27affcf2f2d117cb'
BASE = {
    'lab-cpu-small': '0a8c995fe8c8fb3ead7518ce64da333d5d6a11a254fa592c34a20c841a019d3e',
    'lab-gpu-t4': '6d9e5d144813cc59eeb4ffe42cf0eb8287b5f92e0993e32b41050c09bb0c4406',
}
ACTIVATION = re.compile(
    r'^            if \[ "\$\{contains\((\[[^\n]+?\]), data\.coder_workspace_owner\.current\.id\)\}" = "true" \]; then$',
    re.MULTILINE,
)
CLI_START = '              mkdir -m 700 /tmp/lab-student-env/bin\n'
HOME_GATE = ('            if [ "${local.gate_enabled && !local.template_preview '
             '&& local.posix_id != null && local.home_claim != null}" = "true" ]; then')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def render(source, training_owners):
    """Split the old shared guard. Only the Python environment becomes general."""
    matches = list(ACTIVATION.finditer(source))
    if len(matches) != 1 or set(json.loads(matches[0].group(1))) != set(training_owners):
        raise ValueError('Unexpected activation guard')
    if source.count(CLI_START) != 1 or source.count(OLD_CLI_DIGEST) != 1:
        raise ValueError('Unexpected CLI installation')
    guard = matches[0].group()
    if not source.index(guard) < source.index(CLI_START) < source.index(OLD_CLI_DIGEST):
        raise ValueError('Unexpected launcher order')
    source = source.replace(guard, HOME_GATE)
    source = source.replace(CLI_START, '            fi\n' + guard + '\n' + CLI_START)
    return source.replace(OLD_CLI_DIGEST, CLI_DIGEST)


def build(name, original, training_owners):
    if digest(original) != BASE[name]:
        raise ValueError('Source version does not match the approved template')
    launcher = CLI.read_bytes()
    if digest(launcher) != CLI_DIGEST:
        raise ValueError('Unexpected training CLI')
    output = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(original)) as src, tarfile.open(fileobj=output, mode='w') as dest:
        for path in ('main.tf', 'scripts/lab_train.py'):
            if src.getnames().count(path) != 1 or not src.getmember(path).isfile():
                raise ValueError('Missing unique file ' + path)
        for item in src:
            if not item.isfile():
                dest.addfile(item)
                continue
            content = src.extractfile(item).read()
            if item.name == 'main.tf':
                content = render(content.decode(), training_owners).encode()
            elif item.name == 'scripts/lab_train.py':
                if digest(content) != OLD_CLI_DIGEST:
                    raise ValueError('Source archive contains an unverified CLI')
                content = launcher
            item.size = len(content)
            dest.addfile(item, io.BytesIO(content))
    return output.getvalue()

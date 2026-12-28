"""Recover the untracked offline agents for one private, disposable CPU build."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parent
AGENTS = Path('opt/lab-tools/agents')
NODE = Path('offline/node/node-v24.22.3-linux-x64.tar.xz')


def agent_files(member, folder):
    member = tarfile.data_filter(member, folder)
    path = Path(member.name)
    if path in AGENTS.parents and member.isdir():
        return member
    if not path.is_relative_to(AGENTS) or '..' in path.parts:
        raise ValueError('unexpected path in the agents layer')
    if member.islnk() or member.issym():
        base = path.parent if member.issym() else Path()
        target = Path(os.path.normpath(base / member.linkname))
        if not target.is_relative_to(AGENTS):
            raise ValueError('link leaves the agents tree')
    return member


def recover(archive, digest, work):
    """Read only a pinned COPY layer. Never extract the whole image or run its scripts."""
    with tempfile.TemporaryDirectory(dir=work) as stage, tempfile.TemporaryFile(dir=work) as layer:
        filename = 'blobs/sha256/' + digest
        with tarfile.open(archive, 'r:') as image:
            member = image.getmember(filename)
            if not member.isfile():
                raise ValueError('expected a regular layer')
            with image.extractfile(member) as stream:
                shutil.copyfileobj(stream, layer, length=1 << 20)
        layer.seek(0)
        if hashlib.file_digest(layer, 'sha256').hexdigest() != digest:
            raise ValueError('agents layer digest mismatch')
        layer.seek(0)
        with tarfile.open(fileobj=layer, mode='r:gz') as content:
            content.extractall(stage, filter=agent_files)
        agents = Path(stage) / AGENTS
        for name in ('codex', 'claude', 'dsh'):
            command = agents / 'node_modules/.bin' / name
            if not command.is_file() or not os.access(command, os.X_OK):
                raise ValueError(f'incomplete local agents layer ({name})')
        context = work / 'context'
        context.mkdir(mode=0o700)
        (context / NODE.parent).mkdir(parents=True)
        for file in (NODE, 'Dockerfile', 'codex-wrapper.sh'):
            shutil.copy2(ROOT / file, context / file)
        agents.rename(context / 'offline/agents')


def main():
    record = json.loads((ROOT.parent / 'versions.json').read_text())['series']['cpu-dev']['image']
    recover(Path(record['ociArchive']), record['agentsLayerSha256'], Path(sys.argv[1]))


if __name__ == '__main__':
    main()

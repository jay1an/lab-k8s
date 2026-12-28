"""Expand one trusted lab OCI archive into a private build directory.

Buildah 1.33.7 can unpack an unnamed oci-archive: under /var/tmp even
when TMPDIR is set. Supplying an oci: layout avoids that extra root-disk
copy. The caller owns the temporary parent and removes it after import.
This is for locally built bases only, not personal image uploads.
"""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

SHA256 = re.compile(r'sha256:([0-9a-f]{64})')
MAX_METADATA = 4 << 20


def manifest_json(path):
    if path.stat().st_size > MAX_METADATA:
        raise ValueError('oversized offline image metadata')
    return json.loads(path.read_bytes())


def copy_blob(archive, member, target, digest):
    # Repeated empty layers occur in the original VS Code and Jupyter
    # archives. Accept them only if every copy has the expected digest.
    checksum = hashlib.sha256()
    with archive.extractfile(member) as source:
        if target.exists():
            if target.stat().st_size != member.size:
                raise ValueError('conflicting copies of an offline image blob')
            checksum = hashlib.file_digest(source, 'sha256')
        else:
            with target.open('xb') as dest:
                while chunk := source.read(1 << 20):
                    checksum.update(chunk)
                    dest.write(chunk)
    if checksum.hexdigest() != digest:
        raise ValueError('unexpected offline blob digest')


def verify_layout(root, manifest, config):
    def blob(desc):
        match = SHA256.fullmatch(desc['digest'])
        if not match:
            raise ValueError('expected an OCI SHA-256 descriptor')
        path = root / 'blobs/sha256' / match[1]
        if path.stat().st_size != desc['size']:
            raise ValueError('unexpected offline blob size')
        return path

    layout = manifest_json(root / 'oci-layout')
    index = manifest_json(root / 'index.json')
    if layout.get('imageLayoutVersion') != '1.0.0' or index.get('schemaVersion') != 2:
        raise ValueError('unexpected offline image layout')
    descriptor, = index['manifests']
    if manifest and descriptor['digest'] != 'sha256:' + manifest:
        raise ValueError('unexpected offline base manifest')
    image = manifest_json(blob(descriptor))
    actual = image['config']['digest']
    if config and actual != config:
        raise ValueError('unexpected offline image ID')
    platform = manifest_json(blob(image['config']))
    if (platform['os'], platform['architecture']) != ('linux', 'amd64') or not image['layers']:
        raise ValueError('expected a Linux amd64 lab base')
    for layer in image['layers']:
        blob(layer)
    # Import by ID. Never assign an archive-supplied tag to a local image.
    descriptor.pop('annotations', None)
    (root / 'index.json').write_text(json.dumps(index))
    return actual.removeprefix('sha256:')


class _DigestReader:
    """Hash exactly the bytes handed to the streaming tar reader."""

    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()

    def read(self, size):
        data = self.stream.read(size)
        self.digest.update(data)
        return data


@contextmanager
def read_tar(path, checksum):
    # In particular, do not hash the entire CUDA file and then reopen it.
    # Close the tar reader and account for remaining padding before import.
    block = 1 << 20
    with path.open('rb') as stream:
        reader = _DigestReader(stream) if checksum is not None else stream
        with tarfile.open(fileobj=reader, mode='r|', bufsize=block) as tar:
            yield tar
        if checksum is not None:
            while reader.read(block):
                pass
            if reader.digest.hexdigest() != checksum:
                raise ValueError('offline archive checksum mismatch')


def unpack(path, root, *, manifest=None, config=None, checksum=None):
    """Write only fixed metadata files and validated hex blob names to a new directory."""
    parent = root.parent
    if parent.resolve(strict=True) != parent or parent.stat().st_uid != os.getuid() or parent.stat().st_mode & 0o077:
        raise ValueError('expected a private build directory')
    root.mkdir(mode=0o700)
    blobs = root / 'blobs/sha256'
    blobs.mkdir(parents=True)
    with read_tar(path, checksum) as archive:
        for member in archive:
            name = member.name.removeprefix('./')
            if member.isdir() and name in ('', '.', 'blobs', 'blobs/sha256'):
                continue
            if not member.isfile() or member.issparse():
                raise ValueError('expected regular OCI archive files')
            if name in ('index.json', 'oci-layout') and 0 < member.size <= MAX_METADATA:
                with archive.extractfile(member) as source, (root / name).open('xb') as out:
                    out.write(source.read())
            elif match := re.fullmatch(r'blobs/sha256/([0-9a-f]{64})', name):
                copy_blob(archive, member, blobs / match[1], match[1])
            else:
                raise ValueError('unexpected entry in local OCI archive')
    return verify_layout(root, manifest, config)


def load(command, path, *, env, manifest=None, config=None, checksum=None):
    """Use the same verified input path for private builds and manual base recovery."""
    with tempfile.TemporaryDirectory(dir=env['TMPDIR']) as tmp:
        root = Path(tmp) / 'input'
        expected = unpack(path, root, manifest=manifest, config=config, checksum=checksum)
        identity = subprocess.check_output(
            [*command, 'pull', '-q', f'oci:{root}'], env=env, text=True
        ).strip().removeprefix('sha256:')
        if identity != expected:
            raise ValueError('unexpected imported image ID')
        return identity


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    try:
        work = Path(os.environ['TMPDIR'])
        if work.resolve(strict=True) != work or work.stat().st_uid != os.getuid() or work.stat().st_mode & 0o077:
            raise ValueError('expected private scratch under TMPDIR')
        builder = ['buildah', '--root', work / 'store', '--runroot', work / 'run', '--storage-driver', 'overlay']
        print(load(builder, args.archive, env=os.environ))
    except (KeyError, OSError, ValueError, TypeError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        sys.exit(f'Offline image input rejected: {exc}')

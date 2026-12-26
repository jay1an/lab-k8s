"""Check a private release receipt before touching a student's DAV service.

The immutable queue package never imports the development tree. The publisher
can approve another known Runtime when both ship the same DAV artifacts. The
worker checks the receipt for the specific running binary on every publish.
"""

import json
import os
from pathlib import Path
import tempfile

import worker_package as package

FILES = (package.LAYOUT, package.PROJECTS, package.OPTIONS, package.RBAC)
FORMAT = 'student-dav-v1'


def manifest(reader, digest):
    package.require(isinstance(digest, str) and package.DIGEST.fullmatch(digest), 'invalid Runtime digest')
    return {
        'protocol': FORMAT,
        'runtime_sha256': digest,
        'files': {str(f): package.sha(reader(f)) for f in FILES},
    }


def receipt_path(state, digest):
    package.require(isinstance(digest, str) and package.DIGEST.fullmatch(digest), 'invalid Runtime digest')
    return state / 'controller-approvals' / (digest + '.json')


def verify(release, state, digest):
    path = receipt_path(state, digest)
    for item in (state, path.parent, path):
        package.private(item)
    expected = manifest(lambda f: (release / f).read_bytes(), digest)
    package.require(json.loads(path.read_bytes()) == expected, 'unexpected Runtime approval')


def install(release, state, receipt):
    """Only called by the publisher after comparing both pinned releases."""
    digest = receipt['runtime_sha256']
    path = receipt_path(state, digest)
    package.require(
        receipt == manifest(lambda f: (release / f).read_bytes(), digest), 'different DAV inputs'
    )
    package.private(state)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    package.private(path.parent)
    if not path.exists() and not path.is_symlink():
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            pending = Path(tmp) / 'receipt'
            with pending.open('x') as stream:
                os.fchmod(stream.fileno(), 0o600)
                json.dump(receipt, stream, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            # Never overwrite an older receipt or follow a concurrent link.
            try:
                os.link(pending, path)
            except FileExistsError:
                pass
    verify(release, state, digest)

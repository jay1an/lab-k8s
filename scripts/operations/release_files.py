"""Local release files are immutable. Share the same rules for programs and archives."""

import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile


def check_directory(directory: Path, *, private=False):
    info = directory.lstat()
    if not (
        stat.S_ISDIR(info.st_mode)
        and info.st_uid == os.getuid()
        and (not private or not info.st_mode & 0o077)
        and directory.resolve() == directory.absolute()
    ):
        kind = 'private' if private else 'local'
        raise RuntimeError(f'unexpected {kind} release directory {directory.name}')


def read(path: Path, limit: int) -> bytes:
    """Read a bounded regular file and check the opened object, not just its name."""
    if not stat.S_ISREG(path.lstat().st_mode):
        raise RuntimeError(f'expected a regular release file {path.name}')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise RuntimeError(f'invalid release file owner or type {path.name}')
        if info.st_size > limit:
            raise RuntimeError(f'release file too large {path.name}')
        data = stream.read(limit + 1)
    if len(data) != info.st_size:
        raise RuntimeError(f'release file changed while reading {path.name}')
    return data


def preserve(path: Path, data: bytes, *, executable=False):
    """Publish a complete file or confirm the bytes already there. Never replace it."""
    def identical():
        if read(path, len(data)) != data:
            raise RuntimeError(f'different release file already exists {path.name}')

    try:
        return identical()
    except FileNotFoundError:
        pass
    with NamedTemporaryFile(dir=path.parent) as pending:
        pending.write(data)
        pending.flush()
        if executable:
            os.fchmod(pending.fileno(), 0o700)
        os.fsync(pending.fileno())
        try:
            os.link(pending.name, path)
        except FileExistsError:
            # A concurrent build won. Its contents still have to match.
            pass
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    identical()

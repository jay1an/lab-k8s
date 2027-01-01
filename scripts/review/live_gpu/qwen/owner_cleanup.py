"""Run inside the acceptance user's temporary CPU workspace, never as root."""

import hashlib
import os
from pathlib import Path
import stat


def remove_exact(trees, *, uid=31101, resume=False, exchange=Path('/exchange')):
    if os.getuid() != uid or not __debug__:
        raise RuntimeError('unexpected QA account')

    def folder(p):
        s = p.lstat()
        assert stat.S_ISDIR(s.st_mode)

    def visit(directory, expected):
        folder(directory)
        assert directory.lstat().st_uid == uid
        children = {entry.name for entry in directory.iterdir()}
        if directory.parent == Path('LabRuns') and 'packages' in children:
            expected = dict(expected, packages={})
        assert children == set(expected) or (resume and children <= set(expected))
        for name in children:
            assert name and '/' not in name and not name.startswith('.')
            value = expected[name]
            file = directory / name
            if isinstance(value, dict):
                visit(file, value)
            else:
                s = file.lstat()
                assert stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_uid == uid
                if value == 'log':
                    assert name in ('console.log', 'console-peer.log') and 0 < s.st_size < (2 << 20)
                else:
                    assert len(value) == 64 and s.st_size < (1 << 30)
                    with file.open('rb') as stream:
                        assert hashlib.file_digest(stream, 'sha256').hexdigest() == value
                ordered.append((file, False, s))
        ordered.append((directory, True, directory.lstat()))

    ordered = []
    for root in (Path('projects'), Path('LabRuns'), exchange):
        folder(root)
        assert trees[root.name]
        for key, expected in trees[root.name].items():
            assert key and '/' not in key and not key.startswith('.')
            path = root / key
            if not resume or os.path.lexists(path):
                visit(path, expected)

    # All three roots must be fully accounted for before the first unlink.
    for path, directory, before in ordered:
        after = path.lstat()
        assert (after.st_dev, after.st_ino, after.st_mode) == (before.st_dev, before.st_ino, before.st_mode)
        if directory:
            path.rmdir()
        else:
            assert after.st_mtime_ns == before.st_mtime_ns and after.st_nlink == 1
            path.unlink()

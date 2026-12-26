"""Verify or replace one pinned module of the control-01 paper receiver.

The timer starts a fresh interpreter on each invocation. Both known builds
share the same queue, receipt format and lock. An ongoing invocation can
finish on the previous code. No unit changes, queue access or import of the
working tree into a privileged interpreter.
"""

import argparse
import fcntl
from hashlib import sha256
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

HOME = Path('/usr/local/lib/lab-paper-v2')
MODULE = 'paper_archive/archive.py'
SOURCE = Path(__file__).resolve().parents[2] / 'deploy/platform/nextcloud' / MODULE
OLD = '537be6b348076fc4103cd750decd80193565103bd6c96f60a1bafdaca1930de5'
NEW = '09a33bb91d1ecbaa43ce7d3deb93055da93e3e1bef18f992267997985630aa98'
SAVED = 'archive-' + OLD + '.saved'
UNCHANGED = {
    'paper_v2_runtime.py': '7cf79202fee7bcc0a79b767809fbb0473ba6bc969afe1158d246b23a824d9f94',
    'paper_archive/__init__.py': 'f83ae3580572de49e8e50223aa1200b5349c9616f41ea0cdd03ef96e49239aff',
    'paper_archive/export.py': '3e1171122b36e52794fbc213592966afbd335877feff589365b7b13bb077f656',
}


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def digest(body):
    return sha256(body).hexdigest()


def read_module(path, expected, *, owner):
    # Open once, check the same inode and hash before any use, including rollback.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as handle:
        meta = os.fstat(fd)
        require(stat.S_ISREG(meta.st_mode) and meta.st_size < 128 * 1024, 'unexpected module type or size')
        if owner is not None:
            require(
                meta.st_uid == owner and meta.st_nlink == 1 and meta.st_mode & 0o7777 == 0o644,
                'unexpected owner or mode for ' + path.name,
            )
        data = handle.read(128 * 1024)
    require(digest(data) in expected, 'unexpected contents of ' + path.name)
    return data


def installed(root, owner):
    for folder in (root, root / 'paper_archive'):
        meta = folder.lstat()
        require(
            folder.resolve(strict=True) == folder
            and stat.S_ISDIR(meta.st_mode)
            and meta.st_uid == owner
            and not meta.st_mode & 0o022,
            'unsafe program directory',
        )
        allowed = (
            {'paper_archive', 'paper_v2_runtime.py', SAVED}
            if folder == root
            else {
                '__init__.py',
                'archive.py',
                'export.py',
            }
        )
        require({p.name for p in folder.iterdir()} <= allowed, 'unexpected receiver file')
    bundle = {name: read_module(root / name, {pin}, owner=owner) for name, pin in UNCHANGED.items()}
    bundle[MODULE] = read_module(root / MODULE, {OLD, NEW}, owner=owner)
    if os.path.lexists(root / SAVED):
        read_module(root / SAVED, {OLD}, owner=owner)
    elif digest(bundle[MODULE]) == NEW:
        raise RuntimeError('missing receiver rollback copy')
    return bundle


def rehearse(bundle):
    """Use exactly these four files and the runtime's synthetic trial only."""
    prefix = []
    if os.geteuid() == 0:
        prefix = ['/usr/bin/setpriv', '--reuid=99', '--regid=99', '--clear-groups', '--no-new-privs']
    with tempfile.TemporaryDirectory(prefix='paper-receiver-', dir='/tmp') as temp:
        root = Path(temp)
        package = root / 'paper_archive'
        package.mkdir()
        for name, body in bundle.items():
            path = root / name
            path.write_bytes(body)
            path.chmod(0o644)
        package.chmod(0o755)
        root.chmod(0o755)
        subprocess.run(
            prefix + ['/usr/bin/python3', '-IBS', str(root / 'paper_v2_runtime.py'), 'trial'],
            cwd=root,
            env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'},
            check=True,
            timeout=60,
        )


def persist(path, data, *, replace):
    """Publish complete bytes in the same directory and sync the name change."""
    fd, name = tempfile.mkstemp(prefix='.paper-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
            out.flush()
            os.fchmod(fd, 0o644)
            os.fsync(fd)
        if replace:
            os.replace(name, path)
        else:
            os.link(name, path)
            os.unlink(name)
        parent = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)
    finally:
        Path(name).unlink(missing_ok=True)


def update(root, owner, source, action):
    """Serialize cooperating operators. The receiver never imports the recovery file."""
    lock = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        before = installed(root, owner)
        previous = before[MODULE]
        target = OLD if action == 'rollback' else NEW
        saved = root / SAVED
        if target == NEW:
            candidate = read_module(source, {NEW}, owner=None)
        elif digest(previous) == OLD:
            candidate = previous
        else:
            candidate = read_module(saved, {OLD}, owner=owner)
        after = {**before, MODULE: candidate}
        rehearse(after)
        if action == 'check' or before == after:
            print('PASS installed', digest(previous)[:12], 'candidate', target[:12], 'no change')
            return
        require(action in ('install', 'rollback'), 'unexpected action')
        require(installed(root, owner) == before, 'receiver changed during trial')
        if action == 'install':
            if not os.path.lexists(saved):
                persist(saved, previous, replace=False)
            require(read_module(saved, {OLD}, owner=owner) == previous, 'rollback copy differs')
        persist(root / MODULE, candidate, replace=True)
        require(installed(root, owner) == after, 'unexpected installed release')
        print('PASS installed', target[:12], 'next normal cycle uses this version')
    finally:
        os.close(lock)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'install', 'rollback'))
    args = parser.parse_args()
    require(os.uname().nodename == 'lab-control-01', 'use control-01')
    if args.action != 'check':
        require(
            os.geteuid() == 0 and sys.flags.isolated and sys.dont_write_bytecode,
            'the platform operator must use root and /usr/bin/python3 -IB',
        )
    os.umask(0o077)
    update(HOME, 0, SOURCE, args.action)


if __name__ == '__main__':
    main()

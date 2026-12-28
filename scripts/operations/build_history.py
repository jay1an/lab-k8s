"""Verify 01's sealed build archive or materialize one original path.

The migration is over. This command has no discovery, deletion or migration
mode. A catalog pinned to this release lists only historical build outputs.
Runtime stores, workspaces, credentials and deployment state are out of scope.
"""

import argparse
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import archive_disk
import operator_site

LAB = Path(__file__).resolve().parents[3]
ARCHIVE = archive_disk.ROOT / 'history-01/retained'
CATALOG_SHA256 = '17d45de675e0f42e9a6cc6a17fc75197230ef14233027178169ab6bf047ec6be'


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def _hash(path, before):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), 'rb') as stream:
        require(os.path.samestat(before, os.fstat(stream.fileno())), 'file replaced during read')
        value = hashlib.file_digest(stream, 'sha256').hexdigest()
    after = path.lstat()
    require(before.st_ctime_ns == after.st_ctime_ns and os.path.samestat(before, after), 'file changed')
    return value


def inspect(root):
    """Fingerprint a file or directory without following links.

    Store the original permissions and mtimes per path, separately from the
    identity of the read-only object that can serve multiple old builds.
    """
    device = root.lstat().st_dev
    metadata = []
    total = 0
    digest = hashlib.sha256()

    def visit(path):
        nonlocal total
        info = path.lstat()
        require(info.st_dev == device and info.st_uid == os.getuid() and info.st_gid == os.getgid()
                and not info.st_mode & 0o7000 and not os.listxattr(path, follow_symlinks=False),
                'unexpected ownership, mount or attributes')
        name = str(path.relative_to(root))
        mode = stat.S_IMODE(info.st_mode)
        metadata.append([name, mode, info.st_mtime_ns])
        if stat.S_ISREG(info.st_mode):
            value = _hash(path, info)
            total += info.st_size
        else:
            require(stat.S_ISDIR(info.st_mode), 'expected regular file or directory')
            value = 'directory'
        digest.update(json.dumps([name, mode & 0o555, value]).encode() + b'\n')
        if value == 'directory':
            for child in sorted(path.iterdir()):
                visit(child)
            require(path.lstat().st_ctime_ns == info.st_ctime_ns, 'directory changed')

    visit(root)
    return {'sha256': digest.hexdigest(), 'size': total, 'metadata': metadata}


def _read_catalog(path, expected):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
            and info.st_size <= 4 << 20 and not info.st_mode & 0o077, 'unexpected catalog')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        data = stream.read((4 << 20) + 1)
    require(hashlib.sha256(data).hexdigest() == expected, 'unexpected catalog digest')
    catalog = json.loads(data)
    require(catalog['version'] == 1 and catalog['paths'], 'empty or unsupported catalog')
    return catalog['paths']


def _sync(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _publish(local, staged, original):
    """Exchange a file OR a directory for the exact symlink, without a gap."""
    libc = ctypes.CDLL(None, use_errno=True)

    def exchange():
        if libc.renameat2(-100, os.fsencode(local), -100, os.fsencode(staged), 2):
            raise OSError(ctypes.get_errno(), 'atomic path exchange failed')

    require(local.is_symlink() and local.readlink() == original, 'expected original link')
    previous = local.lstat()
    exchange()
    if not (os.path.samestat(staged.lstat(), previous) and staged.is_symlink() and staged.readlink() == original):
        exchange()
        raise RuntimeError('local path changed during restore')
    _sync(local.parent)
    staged.unlink()
    _sync(staged.parent)


def _copy(source, destination, metadata):
    """Restore modes and timestamps after copying all payloads, deepest paths first."""
    if source.is_dir():
        shutil.copytree(source, destination, symlinks=True, copy_function=shutil.copyfile)
    else:
        shutil.copyfile(source, destination, follow_symlinks=False)
    for name, mode, mtime in reversed(metadata):
        path = destination / name
        require(path.resolve(strict=True) == path, 'unexpected restore target')
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            os.fchmod(fd, mode)
            os.utime(fd, ns=(mtime, mtime))
            os.fsync(fd)
        finally:
            os.close(fd)


class Archive:
    def __init__(self, lab, base, records):
        self.lab = lab
        self.objects = base / 'objects'
        self.records = records

    def paths(self, name):
        require(name in self.records, 'not in the approved build catalog')
        path = self.lab / name
        key = self.records[name]['sha256']
        require(re.fullmatch('[a-f0-9]{64}', key) and path.is_relative_to(self.lab)
                and '..' not in path.parts and path.parent.resolve(strict=True) == path.parent
                and path.parent.stat().st_dev == self.lab.stat().st_dev, 'unexpected build path')
        return path, self.objects / key

    def verify(self, name, verified):
        local, obj = self.paths(name)
        row = self.records[name]
        require(obj.lstat().st_dev == self.objects.stat().st_dev and obj.resolve(strict=True) == obj,
                'unexpected archive object')
        if obj not in verified:
            actual = inspect(obj)
            require(actual['sha256'] == row['sha256'] and actual['size'] == row['size']
                    and all(not mode & 0o222 for _, mode, _ in actual['metadata']), 'archive object changed')
            verified.add(obj)
        if local.is_symlink():
            require(local.readlink() == obj, 'unexpected local link')
            return 'linked'
        actual = inspect(local)
        require(all(actual[k] == row[k] for k in actual), 'restored build has changed')
        return 'local'

    def restore(self, name):
        verified = set()
        if self.verify(name, verified) == 'local':
            return
        path, obj = self.paths(name)
        row = self.records[name]
        # An independently restored member of the same original hard-link
        # family can supply the inode. Unrelated identical copies stay separate.
        peer = None
        for sibling in row.get('hardlinks', []):
            if self.verify(sibling, verified) == 'local':
                require(self.records[sibling] == row, 'inconsistent hard links')
                peer, _ = self.paths(sibling)
                break
        require(shutil.disk_usage(path.parent).free > (0 if peer else row['size']) + (40 << 30),
                'insufficient free space on system disk')
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp) / 'restore'
            if peer:
                os.link(peer, staged, follow_symlinks=False)
            else:
                _copy(obj, staged, row['metadata'])
            actual = inspect(staged)
            require(all(actual[k] == row[k] for k in actual), 'restored bytes or metadata differ')
            _publish(path, staged, obj)
        require(self.verify(name, verified) == 'local', 'check restored build')


def verify_operator():
    # One historical-looking runtime pack still contains a trusted executable.
    # Matching the bytes behind a link is insufficient for the account worker.
    operator_site.read(operator_site.local_user(), LAB / 'development').check_binary()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('list', 'verify', 'restore'))
    parser.add_argument('--only', help='exact path printed by list, relative to the lab directory')
    args = parser.parse_args()
    if args.action == 'restore' and not args.only:
        parser.error('restore needs --only for one exact build path')

    archive_disk.check_volume()
    require(LAB == Path('/home/jay1an/coder') and os.getuid() == LAB.stat().st_uid, 'wrong project owner')
    for directory in (ARCHIVE.parent, ARCHIVE, ARCHIVE / 'objects'):
        archive_disk.check_private(directory)
    receipt = ARCHIVE / 'catalog.json'
    require(stat.S_ISREG(receipt.lstat().st_mode), 'expected regular catalog')
    with os.fdopen(os.open(receipt, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as lock:
        fcntl.flock(lock, (fcntl.LOCK_EX if args.action == 'restore' else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        rows = _read_catalog(receipt, CATALOG_SHA256)
        service = Archive(LAB, ARCHIVE, rows)
        if args.action == 'restore':
            service.restore(args.only)
            print('PASS restored', args.only)
            return
        verified = set()
        names = [args.only] if args.only else sorted(rows)
        for name in names:
            if args.action == 'list':
                require(name in rows, 'not in the approved build catalog')
                print(name)
            else:
                service.verify(name, verified)
        if args.action == 'verify':
            if not args.only:
                verify_operator()
                print('PASS student operator uses the approved local executable')
            print('PASS', len(names), 'paths,', len(verified), 'verified build objects')


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        raise SystemExit(f'Build archive check stopped: {exc}') from None

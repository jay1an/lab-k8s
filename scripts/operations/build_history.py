"""Verify 01's sealed build archive or materialize one original path.

It can restore only an exact catalog entry. For mutable Buildah stores it
checks placement only. It does not open workspaces or deployment credentials.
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
import archive_read
import operator_site
from r71 import archive_images

LAB = Path(__file__).resolve().parents[3]
ARCHIVE = archive_disk.ROOT / 'history-01/retained'
PROGRAMS_SHA256 = '69fc78f34de560f2273a75d9475d68b965dee0025ab0ae42369b2baaae3a1416'
CATALOG_SHA256 = '58cb8c8f6329bf24d5e373ab40485ff9da0e98e0a7ef4d72448c298ab0fb7cda'


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def _hash(path, before):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), 'rb') as stream:
        require(os.path.samestat(before, os.fstat(stream.fileno())), 'file replaced during read')
        if before.st_size >= archive_read.WINDOW and path.is_relative_to(ARCHIVE.parent):
            value = archive_read.ArchiveReader(stream, checksum=True).finish()
        else:
            # Local copies can be in active use by the account service.
            value = hashlib.file_digest(stream, 'sha256').hexdigest()
    after = path.lstat()
    require(before.st_ctime_ns == after.st_ctime_ns and os.path.samestat(before, after), 'file changed')
    return value


def inspect(root):
    """Fingerprint a file or directory without following links.

    Store the original permissions and mtimes per path, separately from the
    identity of the read-only object that can serve multiple old builds.
    """
    return _inventory(root, content=True)


def _inventory(root, *, content):
    """Use the same traversal and ownership rules for quick and full checks."""
    device = root.lstat().st_dev
    metadata = []
    total = 0
    digest = hashlib.sha256() if content else None

    def visit(path):
        nonlocal total
        info = path.lstat()
        require(info.st_dev == device and info.st_uid == os.getuid() and info.st_gid == os.getgid()
                and not info.st_mode & 0o7000 and not os.listxattr(path, follow_symlinks=False),
                'unexpected ownership, mount or attributes')
        name = str(path.relative_to(root))
        mode = stat.S_IMODE(info.st_mode)
        metadata.append([name, mode, info.st_mtime_ns])
        directory = stat.S_ISDIR(info.st_mode)
        require(directory or stat.S_ISREG(info.st_mode), 'expected regular file or directory')
        if not directory:
            total += info.st_size
        if content:
            value = 'directory' if directory else _hash(path, info)
            digest.update(json.dumps([name, mode & 0o555, value]).encode() + b'\n')
        if directory:
            for child in sorted(path.iterdir()):
                visit(child)
            require(path.lstat().st_ctime_ns == info.st_ctime_ns, 'directory changed')

    visit(root)
    result = {'size': total, 'metadata': metadata}
    if content:
        result['sha256'] = digest.hexdigest()
    return result


def _read_manifest(path, expected):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
            and info.st_size <= 4 << 20 and not info.st_mode & 0o077, 'unexpected catalog')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        data = stream.read((4 << 20) + 1)
    require(hashlib.sha256(data).hexdigest() == expected, 'unexpected catalog digest')
    return json.loads(data)


def _read_catalog(path, expected):
    catalog = _read_manifest(path, expected)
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

    def location(self, name):
        local, obj = self.paths(name)
        require(obj.lstat().st_dev == self.objects.stat().st_dev and obj.resolve(strict=True) == obj,
                'unexpected archive object')
        linked = local.is_symlink()
        if linked:
            require(local.readlink() == obj, 'unexpected local link')
        return local, obj, linked

    def status(self):
        """Check paths, permissions and aggregate sizes without reading file data."""
        sizes = {}
        linked = 0
        for name, row in self.records.items():
            local, obj, is_link = self.location(name)
            linked += int(is_link)
            if obj not in sizes:
                actual = _inventory(obj, content=False)
                entries = [(path, mode) for path, mode, _ in actual['metadata']]
                expected = [(path, mode & 0o555) for path, mode, _ in row['metadata']]
                require(entries == expected, 'archive is writable or tree metadata changed')
                require(actual['size'] == row['size'], 'archive size changed')
                sizes[obj] = actual['size']
            if not is_link:
                actual = _inventory(local, content=False)
                require(actual['size'] == row['size'] and actual['metadata'] == row['metadata'],
                        'restored size or metadata changed')
        return linked, len(sizes), sum(sizes.values())

    def verify(self, name, verified):
        local, obj, linked = self.location(name)
        row = self.records[name]
        if obj not in verified:
            actual = inspect(obj)
            require(actual['sha256'] == row['sha256'] and actual['size'] == row['size']
                    and all(not mode & 0o222 for _, mode, _ in actual['metadata']), 'archive object changed')
            verified.add(obj)
        if linked:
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


# These two non-deployable build inputs have independent, fixed manifests.
# They are neither student files nor program releases managed by release_cache.
AUXILIARY = {
    'coder-site': 'a4682e0a79f5371394c9bbae7e792b7c26cc0a090d2a9744513b040a2244acca',
    'bases': '99985e7eb8b116b4b9bdb8f251a8d72489c560e8d8cc904df44764025d67cfce',
}
CACHES = {
    'development/target/joint-build-r10-v1/rootless-store': 'build-r10',
    'development/target/r50-review-aa6/live09/build': 'workspace-cpu-r50',
}


def verify_build_inputs(*, content):
    """Check the retired base exports and the single copy of the Coder downloads."""
    for family, digest in AUXILIARY.items():
        folder = ARCHIVE.parent / family
        archive_disk.check_private(folder)
        index = _read_manifest(folder / 'catalog.json', digest)
        files = (index['files'] if family == 'coder-site' else
                 {key + '.oci.tar': row['sha256'] for key, row in index.items()})
        require(set(files) | {'catalog.json'} == {p.name for p in folder.iterdir()}, 'build inputs changed')
        for name, checksum in files.items():
            path = folder / name
            info = path.lstat()
            require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_size
                    and info.st_dev == folder.stat().st_dev, 'unexpected offline build input')
            if content:
                require(_hash(path, info) == checksum, 'offline build input changed')


def verify_stores():
    """Inspect paths only. The stores are mutable and Buildah commands may take locks."""
    archive_disk.check_build_store(Path.home() / '.local/share/containers/storage')
    for source, name in CACHES.items():
        directory = ARCHIVE.parent / 'build-stores' / name
        archive_disk.check_private(directory)
        link = LAB / source
        require(link.is_symlink() and link.readlink() == directory and link.resolve(strict=True) == directory,
                'unexpected offline store link')


def verify_service_programs(*, content):
    # Only the binaries present at migration are in this snapshot. Later
    # builds are pinned by their own rollout, not by this historical receipt.
    rows = _read_manifest(ARCHIVE.parent / 'service-programs-01.json', PROGRAMS_SHA256)
    folder = archive_disk.service_programs(archive_disk.CONTROL_TARGET)
    archive_disk.check_private(folder)
    for name, row in rows.items():
        match = re.fullmatch(r'(?:lab-(?:policy|runtime|resources)|gpu-collector)-([0-9a-f]{12})', name)
        require(match and row['source'].startswith(match[1]), 'unexpected service program name')
        path = folder / name
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o700
                and info.st_uid == os.getuid() and info.st_dev == folder.stat().st_dev
                and info.st_size == row['bytes'], 'invalid service program ' + name)
        if content:
            require(_hash(path, info) == row['sha256'], 'service program changed ' + name)
    return len(rows)


def verify_operator():
    # One historical-looking runtime pack still contains a trusted executable.
    # Matching the bytes behind a link is insufficient for the account worker.
    operator_site.read(operator_site.local_user(), LAB / 'development').check_binary()


def verify_supporting_inputs(*, content):
    # The first three GPU archives have fixed absolute paths in older recipes
    # and independent restore commands. Keep them out of the generic catalog.
    verify_operator()
    verify_stores()
    verify_build_inputs(content=content)
    count = verify_service_programs(content=content)
    print(f'数据盘上的历史服务程序 {count} 个。')
    linked, images, size = archive_images.audit(content=content)
    print(f'独立 GPU 构建包 {images} 份，共 {size / 2**30:.2f} GiB。'
          f'原路径有 {linked} 个链接、{images - linked} 个本地副本。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status', 'list', 'verify', 'restore'))
    parser.add_argument('--only', help='exact path printed by list, relative to the lab directory')
    args = parser.parse_args()
    if args.action == 'status' and args.only:
        parser.error('status summarizes all paths, use verify --only for one path')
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
        if args.action == 'status':
            linked, objects, size = service.status()
            verify_supporting_inputs(content=False)
            print(f'归档共有 {objects} 个对象，文件共 {size / 2**30:.2f} GiB。'
                  f'原路径有 {linked} 个链接、{len(rows) - linked} 个本地副本。')
            print('已核对构建库位置、离线材料目录和权限同步程序。完整读取归档请使用 verify。')
            return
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
                verify_supporting_inputs(content=True)
                print('PASS build store locations, offline inputs and local student operator')
            print('PASS', len(names), 'paths,', len(verified), 'verified build objects')


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        raise SystemExit(f'Build archive check stopped: {exc}') from None

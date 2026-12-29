"""Relocate exactly three retired, unlinked build archives on control-01.

Only local OCI tar files. Never touch a container store, build context,
workspace, database, NAS or running image. Restore keeps the data copy.
"""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import archive_disk
from archive_read import ArchiveReader

LAB = Path(__file__).resolve().parents[4]
LOCATION = archive_disk.ROOT
# The CUDA base is also referenced at its absolute path in workspace-images/versions.json.
# Keep the three original names and receipts, independent of the content-addressed store.
IMAGES = {
    'target-r15q/cuda-devel.oci.tar': (5162045440, '519a1bc8310e218bbcada569032838bade9c5af00c3ab87c4e5bca57d613a607'),
    'target-r15s/cuda-dev.oci.tar': (12305187328, 'fb698ff2406d36283c219ad2ef7781d090cc88ae99e94d8e0df1dd2c414e524a'),
    'target-r33/gpu-dev.oci.tar': (13376040448, '024403bf9e06f7dd75d456e3eeb211940541fe5429376ea82c8d8634958f1a8e'),
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sync_dir(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def evidence(path, size):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size == size
            and info.st_uid == os.getuid() and not os.listxattr(path), 'archive metadata differs')
    return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mode, info.st_gid, info.st_mtime_ns


def digest(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        return ArchiveReader(stream, checksum=True).finish()


def copy_blocks(src, dst, copied):
    """Compare the entire prefix before appending to an interrupted copy."""
    while copied:
        original = src.read(min(copied, 4 << 20))
        require(original and original == dst.read(len(original)), 'staged prefix mismatch')
        copied -= len(original)
    while chunk := src.read(4 << 20):
        dst.write(chunk)


def verified_copy(source, target, size, expected):
    """Use a private temporary file on the destination filesystem, never a partial final file."""
    before = evidence(source, size)
    part = target.with_suffix('.part')
    if part.exists():
        meta = part.lstat()
        require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and meta.st_uid == os.getuid()
                and meta.st_size <= size, 'unexpected partial file')
    copied = part.stat().st_size if part.exists() else 0
    require(shutil.disk_usage(target.parent).free > size - copied + (40 << 30), 'insufficient free space')
    with source.open('rb') as src, part.open('r+b' if part.exists() else 'x+b') as dst:
        fcntl.flock(src, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if copied:
            print('Resume after checking prefix', target.name, copied, flush=True)
        reader = ArchiveReader(src, checksum=True)
        copy_blocks(reader, dst, copied)
        computed = reader.finish()
        require(computed == expected, 'unexpected source digest')
        dst.flush()
        shutil.copystat(source, part, follow_symlinks=False)
        os.fsync(dst.fileno())
    require(evidence(part, size)[3:] == before[3:] and digest(part) == computed
            and evidence(source, size) == before, 'incomplete or inconsistent image copy')
    os.link(part, target)  # fails if a prior destination exists
    part.unlink()
    sync_dir(target.parent)
    return computed


@dataclass(frozen=True)
class Image:
    path: Path
    copy: Path
    size: int
    expected: str

    @property
    def receipt(self):
        return self.copy.with_suffix('.sha256')

    def linked(self):
        if not self.path.is_symlink():
            return False
        require(self.path.readlink() == self.copy, 'unexpected source link')
        return True

    def verify(self, *, content=True):
        before = evidence(self.copy, self.size)
        receipt = evidence(self.receipt, 65)
        value = self.receipt.read_bytes()
        require(value == (self.expected + '\n').encode(), 'unexpected archive receipt')
        if content:
            require(value == (digest(self.copy) + '\n').encode(), 'original digest not confirmed')
        require(before == evidence(self.copy, self.size) and receipt == evidence(self.receipt, 65),
                'copy or receipt changed')
        return before

    def audit(self, *, content):
        # A deliberate restore is a valid state. Check both copies in that case.
        copy = self.verify(content=content)
        if self.linked():
            return True
        local = evidence(self.path, self.size)
        require(local[3:] == copy[3:], 'local metadata no longer matches archive')
        if content:
            require(self.receipt.read_text() == digest(self.path) + '\n'
                    and evidence(self.path, self.size) == local, 'unexpected local file')
        return False

    def stage(self):
        if self.copy.exists() and self.receipt.exists():
            self.verify()
            return
        require(not self.linked() and not self.receipt.exists(), 'unexpected state before copy')
        if self.copy.exists():
            # Interrupted after publishing the data file. Only the untouched
            # original can attest the staged bytes without a receipt.
            original = evidence(self.path, self.size)
            copied = evidence(self.copy, self.size)
            value = digest(self.path)
            require(original[3:] == copied[3:] and value == digest(self.copy)
                    and original == evidence(self.path, self.size)
                    and copied == evidence(self.copy, self.size), 'unconfirmed copy without receipt')
        else:
            value = verified_copy(self.path, self.copy, self.size, self.expected)
        require(value == self.expected, 'unexpected source digest')
        with tempfile.TemporaryDirectory(dir=self.copy.parent) as tmp:
            receipt = Path(tmp) / 'receipt'
            with receipt.open('x') as stream:
                stream.write(value + '\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.link(receipt, self.receipt)
        sync_dir(self.copy.parent)

    def move(self):
        if self.linked():
            self.verify()
            return
        in_use = subprocess.run(['fuser', '-s', self.path], check=False, timeout=20)
        require(in_use.returncode == 1, 'archive in use')
        before = evidence(self.path, self.size)
        copied = self.verify()
        require(before[3:] == copied[3:] and self.receipt.read_text() == digest(self.path) + '\n',
                'source no longer matches data disk')
        with tempfile.TemporaryDirectory(dir=self.path.parent) as tmp:
            link = Path(tmp) / 'link'
            link.symlink_to(self.copy)
            require(evidence(self.path, self.size) == before and evidence(self.copy, self.size) == copied,
                    'archive changed during verification')
            os.replace(link, self.path)
            sync_dir(self.path.parent)
        require(self.linked() and self.path.samefile(self.copy), 'check disk link')

    def restore(self):
        self.verify()
        if not self.linked():
            evidence(self.path, self.size)
            require(self.receipt.read_text() == digest(self.path) + '\n', 'unexpected local file')
            return
        with tempfile.TemporaryDirectory(dir=self.path.parent) as tmp:
            restored = Path(tmp) / 'restored'
            value = verified_copy(self.copy, restored, self.size, self.expected)
            require(self.linked() and self.receipt.read_text() == value + '\n', 'restore precondition failed')
            os.replace(restored, self.path)
            sync_dir(self.path.parent)


def image_for(name):
    source = LAB / name
    require(source.parent.resolve(strict=True) == source.parent
            and source.parent.stat().st_dev == LAB.stat().st_dev, 'unexpected source directory')
    return Image(source, LOCATION / source.name, *IMAGES[name])


def check_host():
    archive_disk.check_volume()
    require(LAB == Path('/home/jay1an/coder') and os.getuid() == LAB.stat().st_uid, 'wrong project owner')


@contextmanager
def image_lock(*, readonly):
    # The standalone mover and the combined health check share this lock.
    check_host()
    flags = os.O_RDONLY if readonly else os.O_RDWR | os.O_CREAT
    fd = os.open(LOCATION / '.move.lock', flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'rb' if readonly else 'r+b') as lock:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid(),
                'unexpected archive lock')
        fcntl.flock(lock, (fcntl.LOCK_SH if readonly else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        yield


def audit(*, content):
    with image_lock(readonly=True):
        linked = sum(image_for(name).audit(content=content) for name in IMAGES)
    return linked, len(IMAGES), sum(size for size, _ in IMAGES.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['stage', 'move', 'verify', 'restore'])
    parser.add_argument('--only', choices=sorted(IMAGES), help='process a single archive')
    args = parser.parse_args()
    action = args.action
    os.umask(0o077)
    with image_lock(readonly=action == 'verify'):
        for name in IMAGES:
            if args.only and args.only != name:
                continue
            image = image_for(name)
            if action == 'verify':
                require(image.linked(), 'not relocated')
            getattr(image, action)()
            print('PASS', action, name, image.size, flush=True)


if __name__ == '__main__':
    main()

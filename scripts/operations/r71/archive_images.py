"""Relocate exactly three retired, unlinked build archives on control-01.

Only local OCI tar files. Never touch a container store, build context,
workspace, database, NAS or running image. Restore keeps the data copy.
"""
import argparse
from dataclasses import dataclass
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import socket
import stat
import subprocess
import tempfile

LAB = Path(__file__).resolve().parents[4]
LOCATION = Path('/data/lab-assets/offline-builds')
IMAGES = {
    'target-r15q/cuda-devel.oci.tar': 5162045440,
    'target-r15s/cuda-dev.oci.tar': 12305187328,
    'target-r33/gpu-dev.oci.tar': 13376040448,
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
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def copy_blocks(src, dst, copied, computed):
    """Compare the entire prefix before appending to an interrupted copy."""
    while copied:
        original = src.read(min(copied, 4 << 20))
        require(original and original == dst.read(len(original)), 'staged prefix mismatch')
        computed.update(original)
        copied -= len(original)
    while chunk := src.read(4 << 20):
        computed.update(chunk)
        dst.write(chunk)


def verified_copy(source, target, size):
    """Use a private temporary file on the destination filesystem, never a partial final file."""
    before = evidence(source, size)
    part = target.with_suffix('.part')
    if part.exists():
        meta = part.lstat()
        require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and meta.st_uid == os.getuid()
                and meta.st_size <= size, 'unexpected partial file')
    copied = part.stat().st_size if part.exists() else 0
    require(shutil.disk_usage(target.parent).free > size - copied + (40 << 30), 'insufficient free space')
    computed = hashlib.sha256()
    with source.open('rb') as src, part.open('r+b' if part.exists() else 'x+b') as dst:
        fcntl.flock(src, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if copied:
            print('Resume after checking prefix', target.name, copied, flush=True)
        copy_blocks(src, dst, copied, computed)
        dst.flush()
        shutil.copystat(source, part, follow_symlinks=False)
        os.fsync(dst.fileno())
    require(evidence(part, size)[3:] == before[3:] and digest(part) == computed.hexdigest()
            and evidence(source, size) == before, 'incomplete or inconsistent image copy')
    os.link(part, target)  # fails if a prior destination exists
    part.unlink()
    sync_dir(target.parent)
    return computed.hexdigest()


@dataclass(frozen=True)
class Image:
    path: Path
    copy: Path
    size: int

    @property
    def receipt(self):
        return self.copy.with_suffix('.sha256')

    def linked(self):
        if not self.path.is_symlink():
            return False
        require(self.path.readlink() == self.copy, 'unexpected source link')
        return True

    def verify(self):
        before = evidence(self.copy, self.size)
        require(self.receipt.is_file() and not self.receipt.is_symlink() and
                self.receipt.read_text() == digest(self.copy) + '\n', 'original digest not confirmed')
        require(before == evidence(self.copy, self.size), 'copy changed')
        return before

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
            value = verified_copy(self.path, self.copy, self.size)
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
            value = verified_copy(self.copy, restored, self.size)
            require(self.linked() and self.receipt.read_text() == value + '\n', 'restore precondition failed')
            os.replace(restored, self.path)
            sync_dir(self.path.parent)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['stage', 'move', 'verify', 'restore'])
    parser.add_argument('--only', choices=sorted(IMAGES), help='process a single archive')
    args = parser.parse_args()
    action = args.action
    os.umask(0o077)
    require(socket.gethostname() == 'lab-control-01' and LAB == Path('/home/jay1an/coder')
            and os.getuid() == LAB.stat().st_uid != 0, 'wrong host or account')
    require(Path('/data').is_mount() and LOCATION.parent.resolve() == LOCATION.parent
            and LOCATION.parent.stat().st_dev != LAB.stat().st_dev, 'wrong data disk')
    if action == 'stage':
        LOCATION.mkdir(exist_ok=True, mode=0o700)
    require(LOCATION.resolve() == LOCATION and LOCATION.stat().st_mode & 0o777 == 0o700
            and LOCATION.stat().st_uid == os.getuid(), 'expected a private local archive directory')
    with (LOCATION / '.move.lock').open('r' if action == 'verify' else 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name, size in IMAGES.items():
            if args.only and args.only != name:
                continue
            source = LAB / name
            require(source.parent.resolve() == source.parent, 'unexpected source directory')
            image = Image(source, LOCATION / source.name, size)
            if action == 'verify':
                require(image.linked(), 'not relocated')
            getattr(image, action)()
            print('PASS', action, name, size, flush=True)


if __name__ == '__main__':
    main()

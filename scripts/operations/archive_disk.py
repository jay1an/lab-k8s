"""Placement of offline service binaries and sealed build artifacts on 01."""

import os
from pathlib import Path
import socket
import stat
import subprocess

DISK = Path('/data')
ROOT = DISK / 'lab-assets/offline-builds'


def check_volume():
    """Do not silently fall back onto /, a remounted share or an unrelated directory."""
    if (socket.gethostname() != 'lab-control-01' or not os.getuid() or DISK.resolve() != DISK
            or not DISK.is_mount() or DISK.stat().st_dev == Path('/').stat().st_dev):
        raise RuntimeError('expected independent data disk on lab-control-01')
    mount = subprocess.check_output(
        ['findmnt', '--noheadings', '--output', 'SOURCE,FSTYPE', '--mountpoint', str(DISK)],
        text=True, timeout=5,
    ).split()
    if len(mount) != 2 or not mount[0].startswith('/dev/') or mount[1] != 'ext4':
        raise RuntimeError('expected a local ext4 block device on /data')
    check_private(ROOT)


def check_private(folder):
    info = folder.lstat()
    if not (folder.is_relative_to(ROOT) and stat.S_ISDIR(info.st_mode)
            and info.st_dev == DISK.stat().st_dev and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700 and folder.resolve(strict=True) == folder):
        raise RuntimeError('expected private archive directory on the data disk')


def check_build_store(store):
    """On 01 the old Buildah path must point at the actual data-disk directory."""
    check_volume()
    parent = ROOT / 'buildah'
    data = parent / 'storage'
    check_private(parent)
    check_private(data)
    if not (store.is_symlink() and store.lstat().st_uid == os.getuid()
            and store.readlink() == data and store.resolve(strict=True) == data):
        raise RuntimeError('the original Buildah path must point to the data disk')
    return data

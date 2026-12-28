"""Choose a parent for local OCI work. Never write through a historical alias."""

import argparse
import os
import shutil
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'scripts/review'), str(ROOT / 'scripts/operations')]
import archive_disk
from local import scratch


# Measured on 01 with the two GPU bases already cached. Buildah's writable
# layer, commit tar and final image coexist briefly. Keep the usual data
# volume reserve in addition to the peak working set (rounded up).
GPU_BUILD_SPACE = 56 * scratch.GIB


def export_parent(target, archive=None, *, gpu_build=False):
    """Keep Buildah scratch and final output on one filesystem for atomic publication."""
    on_control = socket.gethostname() == 'lab-control-01'
    if on_control:
        archive_disk.check_volume()
        if not scratch.data_disk_available(scratch.DATA_DISK):
            raise RuntimeError('01 data disk unavailable or low on space')
        if gpu_build and shutil.disk_usage(archive_disk.DISK).free < GPU_BUILD_SPACE + scratch.MIN_FREE:
            threshold = (GPU_BUILD_SPACE + scratch.MIN_FREE) // scratch.GIB
            raise RuntimeError(f'GPU build needs {threshold} GiB available on the data disk')

    if archive:
        # A caller may request a specific new filename. Never publish to
        # a directory of retained inputs, even via a compatibility link.
        if not os.path.basename(archive) or '\n' in os.fspath(archive):
            raise ValueError('expected a new archive filename')
        if os.path.lexists(archive):
            raise FileExistsError('image output already exists, choose a new path')
        parent = Path(archive).parent.resolve()
        if parent.is_relative_to(archive_disk.ROOT) and not parent.is_relative_to(archive_disk.ROOT / 'generated'):
            raise RuntimeError('reserved offline archive path')
        if on_control:
            disk = archive_disk.DISK
            if not parent.is_relative_to(disk):
                raise RuntimeError('choose a new output path on the data disk')
            # Reject nested mounts before creating any directories there.
            ancestor = next(p for p in (parent, *parent.parents) if p.exists())
            if ancestor.stat().st_dev != disk.stat().st_dev:
                raise RuntimeError('expected an output on the same data disk')
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        return parent

    if not on_control:
        target.mkdir(exist_ok=True)
        return target
    parent = archive_disk.ROOT / 'generated'
    parent.mkdir(mode=0o700, exist_ok=True)
    archive_disk.check_private(parent)
    return parent


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive')
    parser.add_argument('--gpu-build', action='store_true')
    parser.add_argument('--shared-store', type=Path)
    args = parser.parse_args()
    try:
        if args.shared_store and socket.gethostname() == 'lab-control-01':
            archive_disk.check_build_store(args.shared_store)
        print(export_parent(ROOT / 'target', args.archive, gpu_build=args.gpu_build))
    except (OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))

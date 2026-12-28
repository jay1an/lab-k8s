"""Keep disposable test I/O away from the control node's etcd device when possible."""
from enum import Enum
import os
from pathlib import Path
import shutil
import socket
import stat
import tempfile

DATA_DISK = Path('/data/lab-assets')
RAM = Path('/dev/shm')
GIB = 1024**3
MIN_FREE = 20 * GIB


def data_disk_available(folder):
    try:
        info = folder.stat()
        return (
            folder.is_dir()
            and folder.resolve() == folder
            and info.st_uid == os.geteuid()
            and not info.st_mode & 0o022
            and os.access(folder, os.W_OK | os.X_OK)
            and info.st_dev != Path('/').stat().st_dev
            and folder.parent.is_mount()
            and shutil.disk_usage(folder).free >= MIN_FREE
        )
    except OSError:
        return False


def scratch_parent():
    # Keep an explicit caller's choice, including the private directory inherited
    # from check.py. Never create a replacement for a missing /data mount.
    if any(os.environ.get(name) for name in ('TMPDIR', 'TEMP', 'TMP')):
        return None
    if socket.gethostname() == 'lab-control-01' and data_disk_available(DATA_DISK):
        return DATA_DISK
    return None


def temporary(prefix):
    return tempfile.TemporaryDirectory(prefix=prefix, dir=scratch_parent())


def go_build_cache(work, default):
    """Keep generated objects off the control disk. Offline modules stay in place."""
    if os.environ.get('XDG_CACHE_HOME') or Path(work).parent != DATA_DISK or scratch_parent() != DATA_DISK:
        return default

    return private_go_cache()


def private_go_cache():
    # Reuse across checkouts, but never repair or follow an existing unsafe path.
    cache = DATA_DISK / '.lab-review-go-build'
    cache.mkdir(mode=0o700, exist_ok=True)
    info = cache.lstat()
    if not (
        stat.S_ISDIR(info.st_mode)
        and stat.S_IMODE(info.st_mode) == 0o700
        and info.st_uid == os.geteuid()
        and info.st_dev == DATA_DISK.stat().st_dev
    ):
        raise RuntimeError(f'请核对编译缓存目录 {cache} 的类型、属主和权限，或显式指定私有 GOCACHE')
    return cache


def memory_headroom():
    available = next(int(row.split()[1]) * 1024 for row in Path('/proc/meminfo').read_text().splitlines()
                     if row.startswith('MemAvailable:'))
    # Limit the fixture by both the host and the current cgroup's ancestors.
    root = Path('/sys/fs/cgroup')
    group = next(row[3:] for row in Path('/proc/self/cgroup').read_text().splitlines()
                 if row.startswith('0::/'))
    current = (root / group.lstrip('/')).resolve()
    if not current.is_relative_to(root):
        return 0
    while current != root:
        limit = (current / 'memory.max').read_text().strip()
        if limit != 'max':
            available = min(available, int(limit) - int((current / 'memory.current').read_text()))
        current = current.parent
    return available


class Fixture(Enum):
    # (tmpfs space, host and cgroup headroom) in GiB. The isolated
    # database is under 200 MiB even during parallel migration tests.
    # Nextcloud also unpacks the web tree and stores upload bodies.
    POSTGRES = (2, 6)
    CLOUD = (4, 8)


def fixture_parent(kind: Fixture):
    tmpfs, available = kind.value
    # Only the small disposable databases and local Nextcloud tree use RAM.
    # Synchronous SQLite and Postgres writes can stall on the rotating disk.
    # Build outputs and executables must stay off the noexec RAM mount.
    if socket.gethostname() == 'lab-control-01':
        try:
            if (RAM.is_mount() and RAM.resolve() == RAM and os.access(RAM, os.W_OK | os.X_OK)
                    and shutil.disk_usage(RAM).free >= tmpfs * GIB
                    and memory_headroom() >= available * GIB):
                return RAM
        except (OSError, ValueError, StopIteration, IndexError):
            pass
    return scratch_parent()

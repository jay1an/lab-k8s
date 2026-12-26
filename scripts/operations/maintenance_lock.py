"""Shared bounded wait for interactive releases.

The account worker takes backend.lock briefly on every tick. Wait only for
the initial lock set. Never repeat a release, even when its own I/O fails.
The periodic worker and the credential renewer keep their nonblocking ticks.
"""

from contextlib import contextmanager, ExitStack
import fcntl
import os
import stat
import sys
import time


def _open(path):
    fd = os.open(path, os.O_NOFOLLOW | os.O_NONBLOCK | os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        meta = os.fstat(fd)
        if (
            not stat.S_ISREG(meta.st_mode)
            or meta.st_nlink != 1
            or meta.st_uid != os.geteuid()
            or meta.st_mode & 0o022
        ):
            raise SystemExit('维护锁文件的类型、属主或权限异常，请核对部署目录。')
        return os.fdopen(fd, 'ab')
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def maintenance(*paths, timeout=10.0):
    if not paths or len(set(paths)) != len(paths) or timeout < 0:
        raise ValueError('select distinct maintenance locks and a non-negative timeout')
    deadline = time.monotonic() + timeout
    announced = False
    while True:
        with ExitStack() as locks:
            for path in paths:
                handle = locks.enter_context(_open(path))
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    break
            else:
                yield
                return
        # Do not hold an earlier lock while waiting for a later one.
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise SystemExit('维护操作仍在进行，已停止。本次操作尚未开始，请待前一项结束后重试。')
        if not announced:
            print('账号后台或另一项维护正在运行，等待其完成。', file=sys.stderr, flush=True)
            announced = True
        time.sleep(min(0.25, remaining))

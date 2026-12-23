"""Serialize access to the private PostgreSQL instance, including manual invocations."""
from contextlib import contextmanager
import fcntl
import sys


@contextmanager
def single_runner(state, stage):
    labels = {'probe': '镜像检查', 'review': '审核核对', 'prepare': '双节点准备', 'verify': '运行验收'}
    with (state / 'runner.lock').open('a+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.seek(0)
            active = labels.get(lock.read(32).strip(), '其他试点操作')
            print(f'正在进行{active}，已跳过重复操作。无需重试，当前任务会继续运行。', file=sys.stderr)
            raise SystemExit(75) from None
        lock.seek(0)
        lock.truncate(0)
        lock.write(stage)
        lock.flush()
        try:
            yield
        finally:
            lock.truncate(0)

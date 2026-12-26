"""Plan or renew the earliest expiring DAV endpoint. Never process two at once."""

import argparse
from contextlib import contextmanager, ExitStack
import fcntl
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from student_control import CONTROL, STATE, Guard, check, context
from dav_rotation import Rotation, dav
from dav_service import Service
from lab_health.cluster import Cluster


@contextmanager
def exclusive(folder):
    paths = [
        STATE / 'consumer.lock',
        STATE / 'worker.lock',
        CONTROL / 'target/r71/backend.lock',
        CONTROL / 'target/r71/cloud.lock',
    ]
    if folder.name == 'dav-tls':
        paths.extend(folder.parent / name for name in ('mount.lock', '.cloud-revoke.lock'))
    with ExitStack() as stack:
        for path in paths:
            check(not path.is_symlink())
            lock = stack.enter_context(path.open('a'))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def plan(cluster, target, now):
    endpoints = list(dav.active_endpoints(cluster))
    receipts = [dav.inspect(e, dav.receipt_folder(e, target), now) for e in endpoints]
    print(dav.status(receipts, now).detail)
    for actual, expected in zip(dav.connections(cluster, endpoints), receipts, strict=True):
        check(actual == expected.fingerprint, 'trust')
    due = [
        (item.until, endpoint)
        for item, endpoint in zip(receipts, endpoints, strict=True)
        if 0 < item.until - now <= dav.WINDOW * 86400
    ]
    if due:
        print(f'有 {len(due)} 条连接进入换证期。一次只处理最早到期的一条。')
        return min(due, key=lambda item: item[0])[1]
    print('无需换证。')
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    for name in ('plan', 'renew-due', 'resume', 'rollback'):
        actions.add_argument('--' + name, action='store_true')
    args = parser.parse_args()
    target = CONTROL / 'target'
    system = Service(Cluster())
    path = dav.journal(target)
    if args.resume or args.rollback:
        endpoint = Rotation.load(target).endpoint
    else:
        check(not path.exists() and not path.is_symlink(), 'pending')
        endpoint = plan(system.cluster, target, int(time.time()))
        if args.plan or endpoint is None:
            return

    context()
    with exclusive(dav.receipt_folder(endpoint, target)):
        if args.renew_due:
            operation = Rotation.begin(endpoint, system, target)
        else:
            operation = Rotation.load(target)
            check(operation.endpoint == endpoint, 'changed')
        try:
            operation.reconcile(system, target, rollback=args.rollback)
        except Exception:
            if args.renew_due and path.is_file():
                operation.reconcile(system, target, rollback=True)
                print('换证中断，已验证恢复原证书。')
            raise
    print('已核对当前绑定、服务证书、网盘连接与控制机记录。')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Never expose certificate material, names, command arguments, or Secret bodies.
        code = exc.issue if isinstance(exc, Guard) else type(exc).__name__
        print(f'已停止（{code}）。', file=sys.stderr)
        if dav.journal(CONTROL / 'target').exists():
            print('仍有未完成的换证。核对服务后用 --resume 继续，或 --rollback 恢复。', file=sys.stderr)
        sys.exit(1)

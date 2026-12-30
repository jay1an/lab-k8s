"""Rehearse the platform from lab-control-01, without changing a production service."""
import argparse
import json
import os
from pathlib import Path
import resource
import signal
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from maintenance_lock import maintenance
from recovery02 import exercise, kube, rollout


def main():
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['images', 'probe', 'sites', 'rehearse', 'enable-readiness',
                                           'rollback-readiness', 'verify-readiness'])
    parser.add_argument('--apply', action='store_true', help='change the platform database template')
    parser.add_argument('--daily', action='store_true', help='open the scheduled Cloud backup with the escrow holder')
    args = parser.parse_args()
    if args.daily and args.action != 'rehearse':
        parser.error('--daily requires rehearse')
    if args.apply and args.action not in ('enable-readiness', 'rollback-readiness'):
        parser.error('--apply requires a template change')
    if args.action == 'images':
        from recovery02.runtime import image_inventory
        print(json.dumps(image_inventory(), indent=2, sort_keys=True))
        return
    kube.context()
    if args.action == 'verify-readiness':
        return run(args)
    lock = kube.ROOT / 'target/r71/recovery-02.lock'
    lock.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with maintenance(lock):
        run(args)


def run(args):
    if args.action == 'probe':
        exercise.check_probe()
    elif args.action in ('sites', 'rehearse'):
        from recovery02 import sites
        sites.rehearsal(include_cloud=args.action == 'rehearse', daily=args.daily)
    elif args.action == 'verify-readiness':
        state = rollout.inspect()
        kube.require(not rollout.plan(state, True), 'probe not installed')
        rollout.runner(state)
        rollout.verify_sql()
    else:
        rollout.maintenance_window(args.action == 'enable-readiness', apply=args.apply)


def interrupted(signum, frame):
    raise KeyboardInterrupt


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, interrupted)
    try:
        main()
    except kube.GuardError as exc:
        raise SystemExit('STOP ' + str(exc)) from None
    except Exception as exc:
        raise SystemExit('STOP ' + type(exc).__name__) from None

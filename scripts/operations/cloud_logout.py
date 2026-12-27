"""Operator command for Keycloak-to-Nextcloud browser session logout."""

import argparse
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cloud_sessions.rollout import change
from maintenance_lock import maintenance
from release_bundle import context, k, require

ROOT = Path(__file__).resolve().parents[2]
LOCKS = ROOT / 'target/r71'


def verify_login():
    subprocess.run([sys.executable, '-IBu', ROOT / 'scripts/review/live_logout.py'], check=True, timeout=150)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', dest='action', action='store_const', const='check', help='dry run (default)')
    mode.add_argument(
        '--apply', dest='action', action='store_const', const='apply', help='install and test with QA'
    )
    mode.add_argument(
        '--verify', dest='action', action='store_const', const='verify', help='repeat QA sign-out'
    )
    mode.add_argument(
        '--rollback', dest='action', action='store_const', const='rollback', help='remove this route'
    )
    args = parser.parse_args()
    require(k('config', 'current-context') == context, 'unexpected operator context')
    with maintenance(LOCKS / 'backend.lock', LOCKS / 'cloud.lock'):
        change(args.action or 'check', verify_login)


if __name__ == '__main__':
    try:
        main()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        raise SystemExit('Cloud session operation incomplete (' + type(exc).__name__ + ')') from None

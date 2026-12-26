"""Legacy rollout entry point for the shared Runtime training grant."""

import sys
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent))
from release_bundle import k, require
import training_scope


def install(user, dry, verify=False):
    training_scope.install(user, dry, verify, report=lambda *row: print('PASS', *row))


if __name__ == '__main__':
    sys.path.insert(0, str(here))
    from services import owner

    require(sys.argv[1:] in (['--check'], ['--apply']), 'use --check or --apply')
    require(k('config', 'current-context') == 'kubernetes-admin@lab-gpu-cloud', 'context')
    install(owner, True)
    if sys.argv[1] == '--apply':
        install(owner, False)

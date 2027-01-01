"""Operator-only adapters for the original service and workspace rollout.

The historical R58 modules open local QA state, create directories and check
the cluster when they load. Only a requested operation may cross this boundary.
Read-only version queries and argument parsing use service_state directly.
"""

from functools import cache
from hashlib import sha256
from importlib import import_module
from pathlib import Path
import sys

from r71.service_state import OWNER_SCOPE
from release_bundle import context, k, require

DIRECTORY = Path(__file__).resolve().parents[3] / 'target/r71'
LEGACY = Path(__file__).resolve().parents[1] / 'r58'
TRIAL_ENVIRONMENTS = ('cpu', 'code', 'gpu')


def _load(name):
    # Historical modules use unqualified sibling imports. Keep that search
    # path local to the load, rather than shadowing modern release modules.
    original = sys.path[:]
    try:
        sys.path.insert(0, str(LEGACY))
        module = import_module(name)
    finally:
        sys.path[:] = original
    require(Path(module.__file__).resolve() == LEGACY / (name + '.py'), 'unexpected rollout adapter')
    return module


@cache
def services():
    """Resolve the checked, local QA bindings just once per operator process."""
    require(k('config', 'current-context') == context, 'unexpected Kubernetes context')
    svc = _load('services')
    owners = ','.join(svc.members)
    require(sha256(owners.encode()).hexdigest() == OWNER_SCOPE, 'training bindings changed')
    return svc


@cache
def templates():
    """Return R58 staging tools only for a historical build or rollout."""
    svc = services()
    tools = _load('templates')
    require(tools.svc is svc, 'different QA service bindings')
    return tools


@cache
def trials():
    """Real QA workspaces require a separate, explicit trial operation."""
    tools = templates()
    runner = _load('template_test')
    require(runner.mod is tools and tuple(runner.choices) == TRIAL_ENVIRONMENTS,
            'different workspace trial inputs')
    return runner

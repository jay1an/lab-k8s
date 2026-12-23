"""Update the inventory refresh in Policy, retaining all existing scopes, limits and workspace identities."""
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / 'r69'))
import inputs
from services import configured, current, deploy, members, ns, policy, prepare, require, runtime, smoke, versionKey

history = inputs.prior.history_release
revision = '8f6ed23e9f183f8e4834152e2e583f4711ff7602'
digest = history.inventory_digest


def release(mode):
    inputs.prior.preflight()
    require(configured(policy) == members, 'training scope')
    controller = current(ns[runtime], runtime)
    require(controller['metadata']['annotations'].get(versionKey) == inputs.digest and
            inputs.prior.scope(controller) == members, 'unexpected Runtime version or handoff scope')
    before = current(ns[policy], policy)
    installed = before['metadata']['annotations'].get(versionKey)
    require(installed in (history.digest, digest), 'unknown Policy version')
    settings = before['spec']['containers'][0]['env']
    require([r.get('value') for r in settings if r['name'] == 'LAB_POLICY_GPU_REFRESH_INTERVAL'] == ['10'],
            'inventory refresh interval changed')
    reverse = mode in ('--check-restore', '--restore')
    source, target, previous = ((history.revision, history.digest, digest) if reverse else
                                (revision, digest, history.digest))
    budgets = inputs.prior.budgets()

    def check():
        require(configured(policy) == members and configured(runtime) == members and
                budgets == inputs.prior.budgets(), 'scope or quota drift')
        history.verify(expected=target)

    if mode == '--verify' or (mode != '--check-restore' and installed == target):
        require(installed == target, 'unexpected Policy version')
        return check()
    require(installed == previous, 'wrong starting release')
    bundle, old, new, start = prepare(policy, source, previous=previous, digest=target)
    require(start == installed and old == before and old['spec']['containers'] == new['spec']['containers'],
            'environment drift')
    dry = mode in ('--check', '--check-restore')
    bundle.install(dry=dry)
    deploy(policy, policy, old, new, check, dry=True)
    if dry:
        return
    smoke(policy, bundle, new)
    if mode == '--stage':
        return
    subprocess.run([sys.executable, '-IB', here.parent / 'platform-backup/check.py'], check=True)
    history.svc.gateway_ready(previous)
    history.svc.health(True)
    inputs.idle()
    require(budgets == inputs.prior.budgets() and current(ns[runtime], runtime) == controller and
            current(ns[policy], policy) == old, 'concurrent edit')
    deploy(policy, policy, old, new, check)
    print('PASS Policy rolled, original limits, training owners and history verified')


if __name__ == '__main__':
    require(len(sys.argv) == 2 and sys.argv[1] in ('--verify', '--check', '--stage', '--release',
                                                  '--check-restore', '--restore'), 'select a phase')
    release(sys.argv[1])

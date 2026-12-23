"""Roll only the fixed job program, retaining the exact three users and all existing quotas."""
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'r60'))
import runtime as prior
from services import configured, current, deploy, members, ns, policy, prepare, require, runtime, smoke, tpl, versionKey

revision = 'f22fb88928c64323ab6ba279b5a98f96ddac7f8e'
digest = '5d2d186f0c9e45a750b3428d34fb8bd510fa23b97580f11e6c564db0ef94e684'
namespace = ns[runtime]


def idle():
    # There can also be an approved or queued request without a Job yet.
    seen = set()
    api = prior.svc.p.identity
    accounts = [tpl.w.a] + [a for a, _ in api.cloud['accounts']()]
    for account in accounts:
        uid = account.get('coder_user_id')
        if uid not in members or uid in seen:
            continue
        with tpl.w.login(account) as session:
            require(api.api(session, prior.svc.p.platform + '/me')['subject']['coder_user_id'] == uid,
                    'training owner mismatch')
            jobs = api.api(session, prior.svc.p.platform + '/training/jobs?limit=1')['items']
            require(not jobs or jobs[0]['status'] in ('succeeded', 'failed', 'timed_out', 'cancelled'),
                    'wait for the active or queued training task')
            seen.add(uid)
    require(seen == set(members), 'training membership')
    prior.idle(False)
    print('PASS no active training, queue, Job or task Pod')


def release(mode):
    prior.preflight()
    before = current(namespace, runtime)
    require(configured(policy) == members and prior.scope(before) == members, 'changed training or handoff scope')
    installed = before['metadata']['annotations'][versionKey]
    require(installed in (digest, prior.digest), 'unrecognized Runtime')
    rollback = mode in ('--restore', '--check-restore')
    target, version, previous = (prior.digest, prior.revision, digest) if rollback else (digest, revision, prior.digest)
    budget = prior.budgets()

    def check():
        prior.verify(members, budget, binary=target)
        require(configured(runtime) == members, 'training owners changed')

    if mode == '--verify' or (installed == target and mode != '--check-restore'):
        return check()
    require(installed == previous, 'not at the expected release')
    parts, old, new, start = prepare(runtime, version, previous=previous, digest=target)
    require(start == installed and before == old and prior.scope(new) == members and
            old['spec']['containers'] == new['spec']['containers'], 'service settings differ')
    dry = mode in ('--check', '--check-restore')
    parts.install(dry=dry)
    deploy(namespace, runtime, old, new, check, dry=True)
    if dry:
        return
    smoke(runtime, parts, new)
    if mode == '--stage':
        return
    subprocess.run([sys.executable, '-IB', HERE.parent / 'platform-backup/check.py'], check=True)
    prior.verify(members, budget, binary=previous)
    idle()
    require(prior.budgets() == budget and current(namespace, runtime) == old, 'runtime or quota edit')
    deploy(namespace, runtime, old, new, check)
    print('PASS verified Runtime and existing scopes, quota and companion services')


if __name__ == '__main__':
    require(len(sys.argv) == 2 and sys.argv[1] in ('--check', '--stage', '--release', '--verify',
                                                  '--check-restore', '--restore'), 'select a phase')
    release(sys.argv[1])

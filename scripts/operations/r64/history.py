"""Read-only owner history update using the existing R59 service rollout."""
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / 'r59'))
import grants
from grants import daily, svc
from services import k, p, policy, require

revision = '8adc37717798d8c2feeb972953272df8d7cbb449'
digest = 'c7da77c38f5fd93a4d92120d7ad2355e75c8aab04cf02f937e5cb3c2f795e3da'
# The R70 inventory change retains the same history and access contracts.
inventory_digest = 'd77fc9a8b6adf5dfa6477f966b8bf5224ecb55c04443c4d7564395b751fba057'
compatible = (digest, inventory_digest)


def verify_history():
    account = svc.tpl.w.a
    require(account['username'] == 'r44qaabf396' and account['coder_user_id'] == svc.members[0], 'QA binding')
    with svc.tpl.w.login(account) as session:
        def read(**query):
            response = session.get(p.identity.base + p.platform + '/training/jobs',
                                   params=query, timeout=10, allow_redirects=False)
            require(response.status_code == 200 and 'no-store' in response.headers.get('Cache-Control', ''),
                    'history unavailable or cached')
            payload = response.json()
            require(set(payload) == {'items', 'next_cursor'} and
                    all('log_tail' not in job and 'owner_id' not in job for job in payload['items']), 'list shape')
            return payload

        original = read()['items']
        require(3 <= len(original) <= 40, 'unexpected QA history size')
        require(read(limit=1)['items'] == original[:1], 'latest job')
        expected = [job['id'] for job in original]
        ids = []
        cursor = None
        for _ in range(9):
            page = read(limit=5, cursor=cursor)
            require(len(page['items']) <= 5, 'page too large')
            ids.extend(job['id'] for job in page['items'])
            cursor = page['next_cursor']
            if not cursor or len(ids) >= len(expected):
                break
        require(ids[:len(expected)] == expected and len(ids) == len(set(ids)), 'missing or repeated job')
        print('PASS newest job, QA history pages, no list logs and no missing rows', len(expected))


def check_gateway(expected=None):
    installed = svc.current(policy, policy)['metadata']['annotations'].get(svc.versionKey)
    require(installed in compatible and (expected is None or expected == installed), 'unexpected history service')
    svc.gateway_ready(installed)


def verify(*, expected=digest):
    check_gateway(expected)
    verify_history()
    svc.health(True)
    grants.verify_grants()
    daily.storage.verify_storage()
    daily.verify_home({sample['Target']['OwnerID']: sample['Want'] for sample in daily.daily_read.targets()})


def run(mode):
    require(k('config', 'current-context') == 'kubernetes-admin@lab-gpu-cloud', 'context')
    require(svc.configured(policy) == svc.members, 'training owners changed')
    if mode == '--verify':
        return verify()
    bundle, before, after, installed = svc.prepare(policy, revision, previous=grants.digest, digest=digest)
    if installed == digest:
        return verify()
    require(before['spec']['containers'][0]['env'] == after['spec']['containers'][0]['env'], 'configuration drift')
    bundle.install(dry=mode == '--check')
    svc.deploy(policy, policy, before, after, verify, dry=True)
    if mode != '--check':
        svc.smoke(policy, bundle, after)
    if mode == '--release':
        subprocess.run([sys.executable, '-IB', here.parent / 'platform-backup/check.py'], check=True)
        svc.health(True)
        svc.deploy(policy, policy, before, after, verify)


if __name__ == '__main__':
    require(len(sys.argv) == 2 and sys.argv[1] in ('--check', '--verify', '--stage', '--release'), 'mode')
    run(sys.argv[1])

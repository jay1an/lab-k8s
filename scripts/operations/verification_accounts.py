"""Select the authorized sign-in fixtures without loading deployment or trial programs.

Each consumer imports its own login transport. A real workspace test can
depend on the trial package, but an ordinary read-only web check must not.
No account or session is cached at import time.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QA_OWNER = '5453e237-fd55-41db-9610-4eb255ae3283'
CLOUD = 'https://cloud.lab.apple1ab.site'
PORTAL = {'qa': 'r44qaabf396', 'a': 'r22a', 'b': 'r22b', 'admin': 'r8-admin'}
ACCOUNTS = {**PORTAL, 'teacher': 'r45-teacher'}


def _profiles(keys, auth):
    if auth.cloud['nc'] != CLOUD:
        raise RuntimeError('unexpected verification origin')
    directory = {}
    if any(key != 'qa' for key in keys):
        for row, _ in auth.cloud['accounts']():
            name = row['username']
            if name in directory:
                raise RuntimeError('ambiguous verification login')
            directory[name] = row
    if 'qa' in keys:
        # The pilot resolver also checks namespace ownership on this cluster.
        account, namespace = auth.pilot()
        name = ACCOUNTS['qa']
        if account['coder_user_id'] != QA_OWNER or namespace != 'coder-u-' + QA_OWNER or name in directory:
            raise RuntimeError('QA identity mismatch')
        directory[name] = account

    selected = {}
    for key in keys:
        name = ACCOUNTS[key]
        account = directory.get(name)
        if not account or account['username'] != name or not account.get('idp_user_id'):
            raise RuntimeError('unexpected verification account')
        selected[key] = account
    return selected


def select(key, auth):
    return _profiles((key,), auth)[key]


def release_profiles(auth, members):
    """Validate the whole operator scope together, before logging in as anyone."""
    profiles = _profiles(PORTAL, auth)
    for field in ('coder_user_id', 'idp_user_id'):
        values = [p.get(field) for p in profiles.values()]
        if not all(isinstance(v, str) and v for v in values) or len(set(values)) != len(values):
            raise RuntimeError('mixed verification identities')
    owners = {p['coder_user_id'] for key, p in profiles.items() if key != 'admin'}
    if len(members) != len(owners) or set(members) != owners:
        raise RuntimeError('unexpected test identities')
    return profiles

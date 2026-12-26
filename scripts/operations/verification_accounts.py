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


def select(key, auth):
    expected = ACCOUNTS[key]
    if auth.cloud['nc'] != CLOUD:
        raise RuntimeError('unexpected verification origin')
    if key == 'qa':
        # The normal pilot resolver validates the namespace on the current
        # cluster. Check both the agreed owner and label even if a caller
        # previously selected a different account for a separate operation.
        account, namespace = auth.pilot()
        if account['coder_user_id'] != QA_OWNER or namespace != 'coder-u-' + QA_OWNER:
            raise RuntimeError('QA identity mismatch')
    else:
        account = next((row for row, _ in auth.cloud['accounts']() if row['username'] == expected), None)
    if not account or account['username'] != expected or not account['idp_user_id']:
        raise RuntimeError('unexpected verification account')
    return account

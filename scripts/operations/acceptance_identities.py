"""Read the four historical release identities without loading old cluster clients.

An administrator's login and OIDC binding come from different rehearsals.
Check both records before supplying any of the credentials to an operator.
"""

import json
from uuid import UUID

from verification_accounts import ACCOUNTS


def _read(target):
    students = json.loads((target / 'prepare-home-r22f/private/accounts.json').read_bytes())['accounts']
    private = target / 'r45-teacher/private'
    teacher = json.loads((private / 'teacher.json').read_bytes())
    binding = json.loads((private / 'admin-binding.json').read_bytes())
    credentials = target / 'prepare-a1-68d115ec/private/browser-accounts.json'
    admin, = [a for a in json.loads(credentials.read_bytes())['accounts'] if a['lab_admin'] is True]
    if (
        sorted(s['username'] for s in students) != sorted((ACCOUNTS['a'], ACCOUNTS['b']))
        or any(s['is_admin'] is not False for s in students)
        or teacher['username'] != ACCOUNTS['teacher']
        or set(binding) != {'username', 'coder_user_id', 'idp_user_id'}
        or admin['username'] != ACCOUNTS['admin']
        or binding['username'] != admin['username']
    ):
        raise ValueError
    administrator = {**binding, 'lab_admin': True, 'password': admin['password']}
    accounts = (*students, teacher, administrator)
    if not all(isinstance(a['password'], str) and a['password'] for a in accounts):
        raise ValueError
    for field in ('coder_user_id', 'idp_user_id'):
        ids = {UUID(a[field]) for a in accounts}
        if len(ids) != len(accounts) or any(not uid.int for uid in ids):
            raise ValueError
    return students, teacher, administrator


def read(target):
    try:
        return _read(target)
    except (KeyError, ValueError, AttributeError, OSError, TypeError):
        # Malformed account rows must never end up in a release log.
        raise RuntimeError('验收账号或身份绑定不完整，请核对本机验收记录') from None

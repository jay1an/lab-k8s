"""Two real QA sessions. Do not accept credentials or an arbitrary account on the command line."""

from pathlib import Path
import json
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'operations'))
import exchange_pilot as auth
from verification_accounts import QA_OWNER, select

HERE = Path(__file__).resolve().parent
HOSTS = ('lab.apple1ab.site', 'coder.lab.apple1ab.site', 'idp.lab.apple1ab.site')


def browser_session(account):
    with auth.login(account) as session:
        return [
            dict(
                name=c.name,
                value=c.value,
                domain=c.domain,
                path=c.path,
                httpOnly=c.has_nonstandard_attr('HttpOnly'),
                secure=True,
            )
            for c in session.cookies
            if c.domain.lstrip('.') in HOSTS
        ]


def verify():
    account = select('qa', auth)  # verifies namespace, username, immutable Coder ID and IdP identity
    payload = {
        'owner': QA_OWNER,
        'uid': auth.nc['mapped'](1, account['idp_user_id']),
        'sessions': [browser_session(account), browser_session(account)],
    }
    # Never put session cookies in process arguments, logs or state files.
    proc = subprocess.run(
        ['node', HERE / 'live_logout.cjs'],
        input=json.dumps(payload),
        text=True,
        stderr=subprocess.DEVNULL,
        timeout=100,
        cwd=HERE,
    )
    if proc.returncode != 0:
        raise RuntimeError('live QA sign-out failed')


if __name__ == '__main__':
    if len(sys.argv) != 1:
        raise SystemExit('no arguments expected')
    try:
        verify()
    except Exception as exc:
        raise SystemExit('Logout verification incomplete (' + type(exc).__name__ + ')') from None

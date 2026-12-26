"""Real, isolated Coder maintenance against a disposable PostgreSQL database."""

import json
from pathlib import Path
import secrets
import sys
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1] / 'operations')]
from local.isolated import postgres
from local.prerequisites import account_tools
from local.scratch import scratch_parent
import coder_maintenance as maintenance
import operator_site
from coder_read_renew import issue


def credentials(name):
    return dict(email=name + '@users.coder.invalid', password=secrets.token_hex(20) + 'A!')


def reject(*args, **kwargs):
    raise AssertionError('unexpected Kubernetes call')


def run():
    binary = Path(account_tools()['LAB_TEST_CODER'])
    with tempfile.TemporaryDirectory(dir=scratch_parent()) as folder, postgres() as env:
        root = Path(folder)
        for part in ('private', 'evidence', 'primary'):
            (root / part).mkdir(mode=0o700)
        dsn = env['LAB_POLICY_TEST_DSN']
        site = operator_site.Site('local', 'isolated', 'test', root, root / 'private', binary)
        site.check_binary()
        owner = credentials('fixture-owner')
        with maintenance.local_server(binary, root / 'primary', dsn) as port:
            api = maintenance.LocalAPI(port, '')
            first = api.call('POST', 'users/first', dict(owner, username='fixture-owner'), expected=(201,))
            api.token = api.call('POST', 'users/login', owner, expected=(201,))['session_token']
            me = api.call('GET', 'users/me')['id']
            assert me == first['user_id']
            student = api.call(
                'POST',
                'users',
                dict(
                    credentials('fixture-student'),
                    username='fixture-student',
                    organization_ids=[first['organization_id']],
                    login_type='password',
                ),
                expected=(201,),
            )
            site.owner_file.write_text(json.dumps(dict(user_id=me)))
            (site.credentials / 'a1-inputs.json').write_text(
                json.dumps(dict(coder_owner_email=owner['email'], coder_owner_password=owner['password']))
            )
            path = 'users/' + student['id']
            with patch.object(maintenance, 'database', return_value=dsn):
                with maintenance.owner_session(site, root, reject) as session:
                    assert session.owner == me and session.token != api.token
                    old = session.token
                    reader = issue(session)
                    assert api.call('GET', 'users/me', token=reader)['id'] == me
                    result = session.call('PUT', path + '/status/suspend', {})
                    assert result['id'] == student['id'] and result['status'] == 'suspended'
                assert session.token is None
                assert api.call('GET', path)['status'] == 'suspended'
                api.call('GET', 'users/me', token=old, expected=(401,))
                assert 'workspaces' in api.call('GET', 'workspaces?limit=1', token=reader)
                assert not list((root / 'evidence').iterdir())
                assert not list(site.credentials.glob('maintenance-*'))
                assert api.call('GET', 'users/me')['id'] == me
                print(
                    'PASS Coder private session, suspension, read-only reader, primary readback and logout'
                )


if __name__ == '__main__':
    run()

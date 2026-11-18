#!/usr/bin/env python3
"""Renew the pilot Policy read credential using the official private API.

Plan by default. The existing maintenance owner authenticates against an
isolated loopback-only instance of the SAME official Coder version/database.
No public authentication settings, users, roles, templates or budgets change.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

SCOPES = ['workspace:read', 'template:read', 'user:read']
ENV = {k: v for k, v in os.environ.items()
       if k.lower() not in ('http_proxy', 'https_proxy', 'all_proxy')}


def kube(*args, body=None):
    r = subprocess.run(['kubectl', *args], env=ENV,
                       input=json.dumps(body).encode() if body is not None else None,
                       capture_output=True, timeout=100)
    if r.returncode:
        raise RuntimeError('candidate Kubernetes operation failed; values omitted')
    return r.stdout


def obj(*args):
    return json.loads(kube(*args, '-o', 'json'))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle', required=True, type=Path)
    p.add_argument('--execute', action='store_true')
    p.add_argument('--revoke-session-id', action='append', default=[],
                   help='Only revoke explicitly reviewed maintenance session IDs; do not renew')
    a = p.parse_args()
    root = Path(__file__).resolve().parents[4]
    bundle = a.bundle.resolve()
    if not a.execute:
        print(json.dumps({'executed': False, 'scopes': SCOPES, 'lifetime_days': 7,
                          'revoke_session_ids': a.revoke_session_id,
                          'public_authentication_changed': False}))
        return
    os.umask(0o077)
    binary = Path('/home/jay1an/coder/target-r9f/release-20261116T134342/runtime-pack/bin/coder')
    version = subprocess.check_output([str(binary), 'version'], env=ENV).decode()
    if 'v2.38.7+2a7bf82' not in version:
        raise ValueError('unexpected maintenance binary version')
    inputs = json.loads((root/'target/prepare-a1-68d115ec/private/a1-inputs.json').read_text())
    owner_id = json.loads((root/'target/prepare-a1-68d115ec/private/coder-first-user.json').read_text())['user_id']
    deployment = obj('-n', 'lab-coder-official', 'get', 'deployment', 'coder')
    container = deployment['spec']['template']['spec']['containers'][0]
    if '--disable-password-auth' not in container['args']:
        raise ValueError('public OIDC-only configuration changed')
    url = base64.b64decode(obj('-n', 'lab-coder-official', 'get', 'secret', 'coder-secrets')['data']['postgres-url']).decode()
    parsed = urllib.parse.urlsplit(url)
    db_ip = obj('-n', 'lab-candidate-r8', 'get', 'service', 'postgres')['spec']['clusterIP']
    authority = parsed.netloc.rsplit('@', 1)[0] + '@' + db_ip + ':' + str(parsed.port or 5432)
    url = urllib.parse.urlunsplit(parsed._replace(netloc=authority))
    run = bundle/'private'/('ro-renew-'+time.strftime('%Y%m%dT%H%M%S', time.gmtime()))
    run.mkdir(mode=0o700)
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    base = 'http://127.0.0.1:'+str(port)
    env = {k: v for k, v in ENV.items() if not k.startswith('CODER_')}
    env.update(CODER_PG_CONNECTION_URL=url, CODER_CACHE_DIRECTORY=str(run/'cache'))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    primary_ip = obj('-n', 'lab-coder-official', 'get', 'service', 'coder')['spec']['clusterIP']
    with opener.open('http://'+primary_ip+':3000/api/v2/buildinfo', timeout=10) as response:
        if json.load(response).get('version') != 'v2.38.7+2a7bf82':
            raise ValueError('live and maintenance Coder versions differ')

    def call(method, path, body=None, token=None, expected=200):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Coder-Session-Token'] = token
        req = urllib.request.Request(base+path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with opener.open(req, timeout=10) as response:
                if response.status != expected:
                    raise RuntimeError('maintenance '+method+' '+path+' returned HTTP '+str(response.status)+', expected '+str(expected))
                data = response.read()
                return json.loads(data) if data else None
        except urllib.error.HTTPError as error:
            raise RuntimeError('maintenance API returned HTTP '+str(error.code)) from None

    session = None
    process = None
    try:
        with (run/'coder.log').open('xb') as log:
            process = subprocess.Popen([str(binary), '--global-config', str(run/'config'), 'server',
                '--http-address=127.0.0.1:'+str(port),
                '--access-url=https://coder-candidate.lab.internal',
                '--provisioner-daemons=0', '--derp-server-enable=false', '--telemetry=false',
                '--oauth2-github-default-provider-enable=false',
                '--external-auth-github-default-provider-enable=false'],
                env=env, stdout=log, stderr=log)
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError('private maintenance server exited; inspect private log')
            try:
                info = call('GET', '/api/v2/buildinfo')
                if info.get('version') != 'v2.38.7+2a7bf82':
                    raise ValueError('unexpected running maintenance version')
                break
            except urllib.error.URLError:
                time.sleep(.2)
        else:
            raise RuntimeError('private maintenance readiness timeout')
        session = call('POST', '/api/v2/users/login',
                       {'email': inputs['coder_owner_email'], 'password': inputs['coder_owner_password']}, expected=201)['session_token']
        if call('GET', '/api/v2/users/me', token=session)['id'] != owner_id:
            raise ValueError('unexpected maintenance owner')
        if a.revoke_session_id:
            for key_id in a.revoke_session_id:
                if len(key_id) != 10 or not key_id.isalnum():
                    raise ValueError('invalid reviewed session ID')
                call('DELETE', '/api/v2/users/'+owner_id+'/keys/'+key_id,
                     token=session, expected=204)
            print(json.dumps({'reviewed_sessions_revoked': len(a.revoke_session_id),
                              'read_credential_changed': False}))
            return
        read = call('POST', '/api/v2/users/'+owner_id+'/keys/tokens',
                    {'token_name': 'policy-ro-'+time.strftime('%Y%m%dT%H%M%S', time.gmtime()),
                     'lifetime': 7*24*3600*1_000_000_000, 'scopes': SCOPES}, session, 201)
        if call('GET', '/api/v2/users/me', token=read['key'])['id'] != owner_id:
            raise ValueError('replacement credential identity differs')
        key_meta = read.get('api_key') or read.get('key_meta')
        if key_meta is not None and 'scopes' in key_meta and set(key_meta['scopes']) != set(SCOPES):
            raise ValueError('replacement credential scopes differ')
        # Input goes through stdin; no credential in argv, output or Git.
        kube('-n', 'lab-policy', 'patch', 'secret', 'lab-policy-coder-read',
             '--type=merge', '--patch-file=/dev/stdin',
             body={'data': {'token': base64.b64encode(read['key'].encode()).decode()}})
        kube('-n', 'lab-policy', 'rollout', 'restart', 'deployment/lab-policy')
        kube('-n', 'lab-policy', 'rollout', 'status', 'deployment/lab-policy', '--timeout=90s')
        result = {'renewed': True, 'scopes': SCOPES, 'lifetime_days': 7,
                  'maintenance_owner_id': owner_id, 'public_authentication_changed': False,
                  'users_or_roles_changed': False, 'policy_rollout_ready': True}
        (bundle/'evidence/coder-read-renewed.json').write_text(json.dumps(result, indent=2))
        print(json.dumps(result))
    finally:
        if session and process and process.poll() is None:
            try:
                call('POST', '/api/v2/users/logout', token=session)
            except Exception:
                pass
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        if isinstance(error, (ValueError, RuntimeError)):
            print('Read credential renewal stopped: '+str(error))
        else:
            print('Read credential renewal stopped: '+type(error).__name__)
        raise SystemExit(1) from None

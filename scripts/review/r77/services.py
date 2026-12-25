"""Disposable Keycloak and Coder with no production credentials or external database."""
from contextlib import contextmanager, ExitStack
import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'scripts/review'))
sys.path.insert(0, str(ROOT/'scripts/operations/r77'))
from local.isolated import postgres
from local.scratch import scratch_parent

CACHE = ROOT/'target/review-round6-joint/auth5-inputs/unpacked'
CODER = ROOT.parent/'snapshot-2026-11-13/server/coder-2.38.7/binaries/coder'
REALM = '/admin/realms/lab-candidate'


def free_url():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return 'http://127.0.0.1:' + str(s.getsockname()[1])


def call(base, method, path, body=None, *, token=None, form=None, bearer=None, idempotency=None, expect=(200, 201, 204)):
    parts = urlsplit(base)
    assert (parts.scheme, parts.hostname) == ('http', '127.0.0.1') and path.startswith('/')
    conn = http.client.HTTPConnection(parts.hostname, parts.port, timeout=12)
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Coder-Session-Token'] = token
    if idempotency:
        headers['Idempotency-Key'] = idempotency
    if bearer:
        headers['Authorization'] = 'Bearer ' + bearer
    if form:
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
        data = urlencode(form)
    else:
        data = None if body is None else json.dumps(body)
    try:
        conn.request(method, path, data, headers)
        res = conn.getresponse()
        raw = res.read()
        if res.status not in expect:
            raise RuntimeError(f'{method} {path.partition("?")[0]} HTTP {res.status}')
        return json.loads(raw) if raw else None
    finally:
        conn.close()


@contextmanager
def service(work, name, args, env, base, health):
    with (work/(name+'.log')).open('wb') as log:
        proc = subprocess.Popen(args, cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)
        try:
            for _ in range(900):
                if proc.poll() is not None:
                    hints = ('postgres', 'permission denied', 'unrecognized', 'oidc', 'URL', 'scheme', 'tls', 'extension')
                    detail = (work/(name+'.log')).read_text(errors='ignore')[-1500:]
                    raise RuntimeError(name+' exited '+str([x for x in hints if x in detail]))
                try:
                    call(base, 'GET', health)
                    break
                except (OSError, RuntimeError, http.client.HTTPException):
                    time.sleep(.25)
            else:
                raise TimeoutError(name)
            yield
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(12)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()


def keycloak(stack, work, env, url, coder, client_secret):
    admin = secrets.token_hex(20)
    jdk = CACHE/'jdk-25.0.5.0.2+1'
    shutil.copytree(CACHE/'keycloak-26.8.2', work/'kc', symlinks=True)
    args = [work/'kc/bin/kc.sh', 'start-dev', '--http-host=127.0.0.1',
            '--http-port='+str(urlsplit(url).port), '--hostname-strict=false']
    stack.enter_context(service(work, 'kc', args,
        dict(env, JAVA_HOME=str(jdk), KC_BOOTSTRAP_ADMIN_USERNAME='admin',
             KC_BOOTSTRAP_ADMIN_PASSWORD=admin, JAVA_OPTS_APPEND='-XX:ActiveProcessorCount=3'),
        url, '/realms/master'))
    # The local database may need more than a minute for Coder's migrations.
    # Obtain a fresh short-lived login before making further fixture changes.
    expires, token = 0, None

    def api(method, path, body=None):
        nonlocal expires, token
        if time.monotonic() >= expires:
            grant = call(url, 'POST', '/realms/master/protocol/openid-connect/token',
                         form=dict(client_id='admin-cli', grant_type='password', username='admin', password=admin))
            token = grant['access_token']
            expires = time.monotonic() + max(1, grant['expires_in'] - 10)
        return call(url, method, path, json.loads(body) if body else None, bearer=token)
    api('POST', '/admin/realms', json.dumps(dict(
        realm='lab-candidate', enabled=True, passwordPolicy='length(5)', internationalizationEnabled=True,
        supportedLocales=['zh-CN', 'en'], defaultLocale='zh-CN', loginTheme='keycloak.v2',
        resetPasswordAllowed=True, registrationAllowed=False, loginWithEmailAllowed=True)))
    for group in ['lab-students', 'lab-teachers']:
        api('POST', REALM + '/groups', json.dumps(dict(name=group)))
    api('POST', REALM + '/clients', json.dumps(dict(clientId='coder', secret=client_secret,
        enabled=True, publicClient=False, standardFlowEnabled=True, redirectUris=[coder+'/api/v2/users/oidc/callback'])))
    return api


def coderd(stack, work, env, url, issuer, client_secret):
    dsn = env['LAB_POLICY_TEST_DSN']
    args = [CODER, 'server', '--global-config', work/'coder-config',
            '--http-address='+urlsplit(url).netloc, '--access-url='+url,
            '--provisioner-daemons=0', '--derp-server-enable=false', '--telemetry=false',
            '--oauth2-github-default-provider-enable=false', '--external-auth-github-default-provider-enable=false',
            '--oidc-scopes=openid,profile,email','--oidc-email-domain=users.coder.invalid','--oidc-allow-signups=true']
    stack.enter_context(service(work, 'coder', args,
        dict(env, CODER_PG_CONNECTION_URL=dsn, CODER_CACHE_DIRECTORY=str(work/'coder-cache'),
             CODER_OIDC_CLIENT_ID='coder', CODER_OIDC_CLIENT_SECRET=client_secret,
             CODER_OIDC_ISSUER_URL=issuer+'/realms/lab-candidate'), url, '/api/v2/buildinfo'))
    password = secrets.token_hex(20)+'T!'
    credentials = dict(email='fixture@users.coder.invalid', password=password)
    call(url, 'POST', '/api/v2/users/first', dict(credentials, username='local-owner'))
    token = call(url, 'POST', '/api/v2/users/login', credentials)['session_token']
    return token, credentials


@contextmanager
def services():
    # Executables must stay off the noexec RAM mount used for test data.
    with TemporaryDirectory(dir=scratch_parent()) as tmp, postgres() as env, ExitStack() as stack:
        work = Path(tmp)
        env['HOME'] = tmp
        env.pop('LD_LIBRARY_PATH', None)
        secret = secrets.token_hex(24)
        issuer, coder = free_url(), free_url()
        api = keycloak(stack, work, env, issuer, coder, secret)
        token, owner = coderd(stack, work, env, coder, issuer, secret)
        yield work, issuer, api, coder, token, owner

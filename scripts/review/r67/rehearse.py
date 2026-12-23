"""Render a disposable classroom realm. No connection to any lab service or identity."""
from contextlib import ExitStack
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess as sp
import sys
import tempfile
import time

import requests

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'target/r67'
BASE = ROOT / 'target/review-round6-joint/auth5-inputs/unpacked'
sys.path.insert(0, str(ROOT / 'scripts/operations/r67'))
from appearance import apply, current, fresh, undo, ensure


def close(proc):
    proc.terminate()
    try:
        proc.wait(timeout=12)
    except sp.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


def serve(stack, work):
    kc = work / 'kc'
    shutil.copytree(BASE / 'keycloak-26.8.2', kc, ignore=shutil.ignore_patterns('data', '*.log'))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    url = 'http://127.0.0.1:' + str(port)
    password = secrets.token_urlsafe(32)
    proc = sp.Popen([kc / 'bin/kc.sh', 'start-dev', '--cache=local', '--http-host=127.0.0.1',
                     '--http-port=' + str(port), '--hostname=' + url], cwd=kc,
                    env=dict(PATH='/usr/bin:/bin', HOME=str(work), JAVA_HOME=str(next(BASE.glob('jdk-*'))),
                             JAVA_OPTS_KC_HEAP='-Xms128m -Xmx512m', KC_BOOTSTRAP_ADMIN_USERNAME='tester',
                             KC_BOOTSTRAP_ADMIN_PASSWORD=password),
                    stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    stack.callback(close, proc)
    client = stack.enter_context(requests.Session())
    client.trust_env = False
    for _ in range(90):
        if proc.poll() is not None:
            raise RuntimeError('local identity service exited')
        try:
            if client.get(url + '/realms/master', timeout=2).status_code == 200:
                break
        except requests.RequestException:
            pass
        time.sleep(1)

    def auth():
        auth = client.post(url + '/realms/master/protocol/openid-connect/token', timeout=15, data=dict(
            client_id='admin-cli', grant_type='password', username='tester', password=password))
        auth.raise_for_status()
        client.headers['Authorization'] = 'Bearer ' + auth.json()['access_token']

    auth()
    realm = url + '/admin/realms/classroom'
    seed = dict(realm='classroom', enabled=True, resetPasswordAllowed=True, internationalizationEnabled=True,
                registrationAllowed=False, bruteForceProtected=True, defaultLocale='zh-CN', supportedLocales=['en', 'zh-CN'],
                attributes={'testattribute': 'sentinel'}, sslRequired='external', rememberMe=False)
    res = client.post(url + '/admin/realms', json=seed, timeout=15)
    res.raise_for_status()
    res = client.post(realm + '/clients', timeout=15, json=dict(
        clientId='exercise', enabled=True, standardFlowEnabled=True, publicClient=True,
        redirectUris=[url + '/end'], webOrigins=[url]))
    res.raise_for_status()

    def call(method, path, body=None):
        res = client.request(method, url + path, data=body, headers={'Content-Type': 'application/json'}, timeout=12)
        res.raise_for_status()
        return res.json() if res.content else None

    return url, call, auth


def main():
    os.umask(0o077)
    OUT.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        work = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=OUT)))
        url, call, auth = serve(stack, work)
        print('Local Keycloak 26.8.2 ready', flush=True)
        realm = '/admin/realms/classroom'
        baseline = current(call, realm)
        fresh(baseline)
        apply(call, realm, baseline)
        print('PASS only displayName, loginTheme and six recovery messages')
        sp.run(['node', Path(__file__).with_name('view.cjs'), url, 'keycloak.v2'], check=True, timeout=100)
        auth()
        undo(call, realm, mail_only=True)
        after, messages = current(call, realm)
        ensure(not any(messages.values()) and after['loginTheme'] == 'keycloak.v2', 'mail-only rollback')
        undo(call, realm)
        restored = current(call, realm)
        fresh(restored)
        print('PASS restored defaults, kept all other realm fields')
    print('PASS local test removed')


if __name__ == '__main__':
    main()

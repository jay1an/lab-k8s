"""Brief loopback-only Coder owner session for the two operations requiring it.

Do not send the maintenance session to another service. A student suspension
and a reader replacement use the same owner check and guaranteed cleanup.
"""

import base64
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
from urllib.parse import urlsplit, urlunsplit

from member_contract import CODER
from operator_site import VERSION, require


def api(host, port, method, path, body=None, *, token=None, expected=(200,)):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Coder-Session-Token'] = token
    conn = http.client.HTTPConnection(host, port, timeout=10)
    try:
        conn.request(
            method, '/api/v2/' + path, json.dumps(body).encode() if body is not None else None, headers
        )
        response = conn.getresponse()
        require(response.status in expected, f'Coder returned HTTP {response.status}')
        data = response.read()
        return json.loads(data) if data else None
    finally:
        conn.close()


def database(kube):
    def resource(ns, kind, name):
        return json.loads(kube('-n', ns, 'get', kind, name, '-o', 'json'))

    def address(ns, name):
        ip = resource(ns, 'service', name)['spec']['clusterIP']
        require(re.fullmatch(r'172\.21\.\d+\.\d+', ip), 'unexpected service')
        return ip

    dep = resource(CODER, 'deployment', 'coder')
    app = dep['spec']['template']['spec']['containers'][0]
    require('--disable-password-auth' in app['args'], 'public OIDC-only configuration changed')
    info = api(address(CODER, 'coder'), 3000, 'GET', 'buildinfo')
    require(info.get('version') == VERSION, 'live Coder version changed')
    secret = resource(CODER, 'secret', 'coder-secrets')
    url = urlsplit(base64.b64decode(secret['data']['postgres-url'], validate=True).decode())
    require(
        url.scheme in ('postgres', 'postgresql')
        and (url.port or 5432) == 5432
        and url.path == '/coder_candidate_r8'
        and url.username,
        'unexpected Coder database',
    )
    ip = address('lab-candidate-r8', 'postgres')
    return urlunsplit(url._replace(netloc=url.netloc.rsplit('@', 1)[0] + '@' + ip + ':5432'))


class LocalAPI:
    def __init__(self, port, owner):
        self.port = port
        self.owner = owner
        self.token = None

    def call(self, method, path, body=None, *, expected=(200,), token=None):
        return api('127.0.0.1', self.port, method, path, body, token=token or self.token, expected=expected)


@contextmanager
def local_server(binary, work, dsn):
    """Launch exactly one private instance, with no provisioners or external login."""
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    cmd = [
        str(binary),
        '--global-config',
        str(work / 'config'),
        'server',
        '--http-address=127.0.0.1:' + str(port),
        '--access-url=https://coder-candidate.lab.internal',
        '--provisioner-daemons=0',
        '--derp-server-enable=false',
        '--telemetry=false',
        '--oauth2-github-default-provider-enable=false',
        '--external-auth-github-default-provider-enable=false',
    ]
    env = {k: os.environ[k] for k in ('HOME', 'PATH', 'USER', 'LANG', 'LC_ALL') if k in os.environ}
    env.update(CODER_PG_CONNECTION_URL=dsn, CODER_CACHE_DIRECTORY=str(work / 'cache'))
    with (work / 'coder.log').open('xb') as log:
        process = subprocess.Popen(cmd, env=env, stdout=log, stderr=log)
    try:
        for _ in range(100):
            require(process.poll() is None, 'private Coder exited')
            try:
                info = api('127.0.0.1', port, 'GET', 'buildinfo')
                require(info.get('version') == VERSION, 'maintenance Coder version changed')
                break
            except ConnectionRefusedError:
                time.sleep(0.2)
        else:
            raise RuntimeError('private Coder readiness timeout')
        yield port
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


@contextmanager
def owner_session(site, bundle, kube):
    site.check_binary()
    marker = bundle / 'evidence/maintenance-logout-failed.json'
    require(not marker.exists(), 'review previous maintenance logout')
    owner = json.loads(site.owner_file.read_text())['user_id']
    dsn = database(kube)
    with tempfile.TemporaryDirectory(prefix='maintenance-', dir=bundle / 'private') as work:
        with local_server(site.binary, Path(work), dsn) as port:
            session = LocalAPI(port, owner)
            inputs = json.loads((site.credentials / 'a1-inputs.json').read_text())
            session.token = session.call(
                'POST',
                'users/login',
                {'email': inputs['coder_owner_email'], 'password': inputs['coder_owner_password']},
                expected=(201,),
            )['session_token']
            try:
                require(session.call('GET', 'users/me')['id'] == owner, 'unexpected maintenance identity')
                yield session
            finally:
                try:
                    session.call('POST', 'users/logout', expected=(200, 204))
                except Exception:
                    marker.write_text('{"logout_failed":true}\n')
                    raise
                finally:
                    session.token = None

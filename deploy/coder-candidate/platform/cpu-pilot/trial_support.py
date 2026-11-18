"""Operator helpers for the two-user CPU trial; importing has no side effects."""
import base64
import contextlib
import json
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'deploy/coder-candidate/platform/r14'))
import control_ops as ops


def sql(statement):
    """Use the existing Policy role, without putting its password in argv."""
    secret = ops.kube('-n', 'lab-policy', 'get', 'secret', 'lab-policy-db')
    url = urllib.parse.urlsplit(base64.b64decode(secret['data']['url']).decode())
    if url.hostname != 'postgres.lab-candidate-r8.svc.cluster.local' or url.port != 5432:
        raise ValueError('unexpected Policy database')
    user, password, database = map(urllib.parse.unquote,
                                  [url.username, url.password, url.path[1:]])
    def escape(value):
        if '\n' in value or '\r' in value:
            raise ValueError('invalid credential format')
        return value.replace('\\', '\\\\').replace(':', '\\:')
    pgpass = ':'.join(escape(v) for v in ['127.0.0.1', '5432', database, user, password])
    script = ('set -eu; umask 077; cpu_trial_dir=$(mktemp -d /tmp/cpu-trial.XXXXXX); '
              'trap \'rm -rf "$cpu_trial_dir"\' EXIT HUP INT TERM; '
              'IFS= read -r cpu_trial_pass; printf "%s\\n" "$cpu_trial_pass" > "$cpu_trial_dir/pgpass"; '
              'unset cpu_trial_pass; PGPASSFILE="$cpu_trial_dir/pgpass" psql -X -A -t '
              '-v ON_ERROR_STOP=1 -h 127.0.0.1 -p 5432 -U '+shlex.quote(user)+' -d '+shlex.quote(database))
    return ops.run(['kubectl', '-n', 'lab-candidate-r8', 'exec', '-i', 'postgres-0',
                    '--', 'sh', '-c', script], input=(pgpass+'\n'+statement+'\n').encode()).decode()


@contextlib.contextmanager
def maintenance(bundle):
    """Official owner API session on loopback; always log out and reap Coder."""
    binary = Path('/home/jay1an/coder/target-r9f/release-20261116T134342/runtime-pack/bin/coder')
    if 'v2.38.7+2a7bf82' not in ops.run([binary, 'version']).decode():
        raise ValueError('unexpected maintenance binary')
    deployment = ops.kube('-n', 'lab-coder-official', 'get', 'deployment', 'coder')
    if '--disable-password-auth' not in deployment['spec']['template']['spec']['containers'][0]['args']:
        raise ValueError('public OIDC-only authentication changed')
    secret = ops.kube('-n', 'lab-coder-official', 'get', 'secret', 'coder-secrets')
    url = urllib.parse.urlsplit(base64.b64decode(secret['data']['postgres-url']).decode())
    db_ip = ops.kube('-n', 'lab-candidate-r8', 'get', 'service', 'postgres')['spec']['clusterIP']
    url = urllib.parse.urlunsplit(url._replace(netloc=url.netloc.rsplit('@', 1)[0]+'@'+db_ip+':5432'))
    run = bundle / 'private' / ('maintenance-'+time.strftime('%Y%m%dT%H%M%S', time.gmtime()))
    run.mkdir(mode=0o700)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    base = 'http://127.0.0.1:'+str(port)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), ops.NoRedirect())
    def call(method, path, body=None, token=None):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Coder-Session-Token'] = token
        req = urllib.request.Request(base+path, method=method, headers=headers,
              data=json.dumps(body).encode() if body is not None else None)
        with opener.open(req, timeout=10) as response:
            raw = response.read()
            return json.loads(raw) if raw else None
    env = {k: v for k, v in ops.ENV.items() if not k.startswith('CODER_')}
    env.update(CODER_PG_CONNECTION_URL=url, CODER_CACHE_DIRECTORY=str(run/'cache'))
    process, session = None, None
    try:
        with (run/'coder.log').open('xb') as log:
            process = subprocess.Popen([str(binary), '--global-config', str(run/'config'), 'server',
                '--http-address=127.0.0.1:'+str(port), '--access-url=https://coder-candidate.lab.internal',
                '--provisioner-daemons=0', '--derp-server-enable=false', '--telemetry=false',
                '--oauth2-github-default-provider-enable=false',
                '--external-auth-github-default-provider-enable=false'], env=env, stdout=log, stderr=log)
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError('private maintenance Coder exited')
            try:
                if call('GET', '/api/v2/buildinfo').get('version') != 'v2.38.7+2a7bf82':
                    raise ValueError('unexpected running maintenance version')
                break
            except urllib.error.URLError:
                time.sleep(.2)
        else:
            raise RuntimeError('maintenance readiness timeout')
        inputs = json.loads((ROOT/'target/prepare-a1-68d115ec/private/a1-inputs.json').read_text())
        owner = json.loads((ROOT/'target/prepare-a1-68d115ec/private/coder-first-user.json').read_text())['user_id']
        session = call('POST', '/api/v2/users/login', {'email': inputs['coder_owner_email'],
                        'password': inputs['coder_owner_password']})['session_token']
        if call('GET', '/api/v2/users/me', token=session)['id'] != owner:
            raise ValueError('unexpected maintenance identity')
        yield session
    finally:
        if session and process and process.poll() is None:
            try:
                call('POST', '/api/v2/users/logout', token=session)
            except Exception:
                (bundle/'evidence/maintenance-logout-failed.json').write_text('{"logout_failed":true}')
        if process:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

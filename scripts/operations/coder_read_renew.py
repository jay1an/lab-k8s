"""Hourly lab-control-01 check. Use --apply to renew only within 48 hours."""
import argparse
import base64
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import syslog
import urllib.request

ROOT = Path('/home/jay1an/coder/development')
ROTATE = ROOT / 'deploy/coder-candidate/platform/r14/rotate_coder_read.py'
DIGEST = '058495562d3439017b575e6d965e0b99e673eb2da7857d9dac097ef4badc4f6f'
STATE = Path.home() / '.local/state/lab-coder-read'
SCOPES = sorted(['workspace:read', 'template:read', 'user:read'])
UTC = dt.timezone.utc


def due(expiry, now):
    return expiry - now <= dt.timedelta(hours=48)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def kube(*args, data=None):
    return subprocess.run(['/usr/bin/kubectl', *args], input=data, capture_output=True,
                          check=True, timeout=110).stdout


def metadata():
    secret = json.loads(kube('-n', 'lab-policy', 'get', 'secret', 'lab-policy-coder-read', '-o', 'json'))
    token = base64.b64decode(secret['data']['token']).decode()
    key = token.partition('-')[0]
    require(re.fullmatch('[a-zA-Z0-9]{10}', key), 'invalid key ID')
    # Select metadata for the currently installed key. No secret in argv or SQL.
    query = f"""BEGIN READ ONLY;
    SELECT json_build_object('expiry',expires_at,'scopes',scopes,'owner',user_id)
    FROM api_keys WHERE id='{key}' AND token_name LIKE 'policy-ro-%';
    COMMIT;"""
    row = json.loads(kube('-n', 'lab-candidate-r8', 'exec', '-i', 'postgres-0', '--',
                          'sh', '-c', 'exec psql -XqAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d coder_candidate_r8',
                          data=query.encode()))
    owner = json.loads((ROOT/'target/prepare-a1-68d115ec/private/coder-first-user.json').read_text())
    require(row['owner'] == owner['user_id'] and sorted(row['scopes']) == SCOPES, 'owner or scopes changed')
    return dt.datetime.fromisoformat(row['expiry']), token


def verify(token):
    kube('-n', 'lab-policy', 'rollout', 'status', 'deployment/lab-policy', '--timeout=90s')
    ip = kube('-n', 'lab-coder-official', 'get', 'svc', 'coder', '-o', 'jsonpath={.spec.clusterIP}').decode()
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    req = urllib.request.Request('http://' + ip + ':3000/api/v2/workspaces?limit=1',
                                 headers={'Coder-Session-Token': token})
    with client.open(req, timeout=10) as r:
        require(r.status == 200 and isinstance(json.load(r), dict), 'workspace check failed')


def log(message, failed=False):
    line = dt.datetime.now(UTC).isoformat() + ' ' + message
    syslog.syslog(syslog.LOG_ERR if failed else syslog.LOG_INFO, line)
    tmp = STATE / 'last.tmp'
    tmp.write_text(line + '\n')
    tmp.replace(STATE / 'last')
    print(line)


def run(apply):
    require(socket.gethostname() == 'lab-control-01', 'wrong host')
    require(kube('config', 'current-context').strip() == b'kubernetes-admin@lab-gpu-cloud', 'wrong context')
    require(hashlib.sha256(ROTATE.read_bytes()).hexdigest() == DIGEST, 'review changed rotation script')
    expiry, token = metadata()
    action = 'skip'
    pending = STATE / 'pending'
    if due(expiry, dt.datetime.now(UTC)):
        if not apply:
            log('due, dry run ' + expiry.isoformat())
            return
        pending.touch()
        with (STATE/'rotation.log').open('wb') as output:
            subprocess.run(['/usr/bin/python3', '-IB', str(ROTATE), '--bundle', str(STATE), '--execute'],
                           check=True, stdout=output, stderr=subprocess.STDOUT)
        expiry, token = metadata()
        require(not due(expiry, dt.datetime.now(UTC)), 'new expiry invalid')
        action = 'renewed'
    elif pending.exists() and apply:
        # Rotation may have stopped between the Secret patch and rollout.
        kube('-n', 'lab-policy', 'rollout', 'restart', 'deployment/lab-policy')
        action = 'resumed rollout'
    if apply and pending.exists():
        kube('-n', 'lab-policy', 'rollout', 'status', 'deployment/lab-policy', '--timeout=90s')
        pending.unlink()
    verify(token)
    log(action + ' expires=' + expiry.isoformat() + ' scopes=verified rollout=ready workspaces=200')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    syslog.openlog('lab-coder-read')
    for directory in (STATE, STATE/'private', STATE/'evidence'):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (STATE/'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            run(args.apply)
        except Exception as exc:
            log('FAIL ' + type(exc).__name__ + ' line=' + str(__import__('traceback').extract_tb(exc.__traceback__)[-1].lineno), True)
            sys.exit(1)

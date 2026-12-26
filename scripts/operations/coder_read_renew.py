"""Check the existing Coder reader. Only --apply can rotate it or retry a rollout."""

import argparse
import base64
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import syslog
import tempfile

if Path(__file__).parent.is_dir():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import coder_reader
from coder_maintenance import owner_session
import operator_site
from operator_site import require

STATE = Path.home() / '.local/state/lab-coder-read'
SECRET = ('secret', 'lab-policy-coder-read')
DEPLOYMENT = 'deployment/lab-policy'


def now():
    return datetime.now(timezone.utc)


def due(expiry, clock):
    return expiry - clock <= timedelta(hours=48)


def kube(*args, data=None):
    result = subprocess.run(
        ['/usr/bin/kubectl', '--context', operator_site.CONTEXT, *args],
        input=data,
        capture_output=True,
        timeout=120,
    )
    require(result.returncode == 0, 'Kubernetes reader operation failed')
    return result.stdout


def replace(site, previous):
    """Only replace the verified version. A concurrent operator wins on conflict."""
    secret = json.loads(kube('-n', 'lab-policy', 'get', *SECRET, '-o', 'json'))
    require(base64.b64decode(secret['data']['token'], validate=True).decode() == previous, 'reader changed')
    version = secret['metadata']['resourceVersion']
    with owner_session(site, STATE, kube) as api:
        token = issue(api)
        patch = [
            dict(op='test', path='/metadata/resourceVersion', value=version),
            dict(op='replace', path='/data/token', value=base64.b64encode(token.encode()).decode()),
        ]
        try:
            require(
                not due(coder_reader.inspect(kube, site.owner_file, token), now()),
                'reader lifetime changed',
            )
            kube(
                '-n',
                'lab-policy',
                'patch',
                *SECRET,
                '--type=json',
                '--patch-file=/dev/stdin',
                data=json.dumps(patch).encode(),
            )
        except Exception:
            # A timeout can mean a successful write. Only revoke a new,
            # unused key after positively identifying a different live key.
            observed = json.loads(kube('-n', 'lab-policy', 'get', *SECRET, '-o', 'json'))
            if observed['data']['token'] != patch[1]['value']:
                key = token.partition('-')[0]
                require(len(key) == 10 and key.isalnum(), 'invalid issued key id')
                api.call('DELETE', 'users/' + api.owner + '/keys/' + key, expected=(204,))
            raise
    expiry, observed = coder_reader.metadata(kube, site.owner_file)
    require(observed == token and not due(expiry, now()), 'new reader verification failed')
    return expiry, token


def issue(api):
    result = api.call(
        'POST',
        'users/' + api.owner + '/keys/tokens',
        {
            'token_name': 'policy-ro-' + now().strftime('%Y%m%dT%H%M%S'),
            'lifetime': 7 * 86400 * 1_000_000_000,
            'scopes': coder_reader.SCOPES,
        },
        expected=(201,),
    )
    token = result['key']
    require(
        api.call('GET', 'users/me', token=token)['id'] == api.owner, 'replacement reader identity differs'
    )
    meta = result.get('api_key') or result.get('key_meta')
    if meta and 'scopes' in meta:
        require(sorted(meta['scopes']) == coder_reader.SCOPES, 'replacement scopes differ')
    return token


def record(message, *, failed=False):
    line = now().isoformat() + ' ' + message
    syslog.syslog(syslog.LOG_ERR if failed else syslog.LOG_INFO, line)
    with tempfile.NamedTemporaryFile(mode='w', dir=STATE, delete=False) as output:
        output.write(line + '\n')
        output.flush()
        os.fsync(output.fileno())
    os.replace(output.name, STATE / 'last')
    print(line)


def run(site, apply):
    expiry, token = coder_reader.metadata(kube, site.owner_file)
    action = 'skip'
    pending = STATE / 'pending'
    if due(expiry, now()):
        if not apply:
            print('Reader due, dry run', expiry.isoformat())
            return
        pending.touch()
        expiry, token = replace(site, token)
        action = 'renewed'
    # If the previous process lost the patch response, readback above already
    # observes a long-lived reader. Retry only the deployment, never issue twice.
    if pending.exists() and apply:
        kube('-n', 'lab-policy', 'rollout', 'restart', DEPLOYMENT)
        action = 'renewed'
    kube('-n', 'lab-policy', 'rollout', 'status', DEPLOYMENT, '--timeout=90s')
    require(
        isinstance(coder_reader.fetch('workspaces?limit=1', kube, token), dict), 'workspace check failed'
    )
    line = f'{action} expires={expiry.isoformat()} scopes=verified rollout=ready workspaces=200'
    if apply:
        pending.unlink(missing_ok=True)
        record(line)
    else:
        print(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    syslog.openlog('lab-coder-read')
    site = operator_site.load()
    for directory in (STATE, STATE / 'private', STATE / 'evidence'):
        operator_site.protected(directory, os.getuid(), directory=True)
    with (STATE / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            run(site, args.apply)
        except Exception as error:
            if args.apply:
                record('FAIL ' + type(error).__name__, failed=True)
            else:
                print('Reader check stopped', type(error).__name__, file=sys.stderr)
            sys.exit(1)


if __name__ == '__main__':
    main()

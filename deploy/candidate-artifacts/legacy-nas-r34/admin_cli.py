"""Operator-only, scoped CLI connection; credentials stay in child environment."""
import contextlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.parse

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'deploy/coder-candidate/home-pilot-r22/operator'))
from common import secret, trial_support

OWNER = '913005cc-de2e-4ecc-a987-8dd770bcaf98'


@contextlib.contextmanager
def connected(bundle):
    url = urllib.parse.urlsplit(secret('lab-policy', 'lab-policy-db', 'url'))
    if url.hostname != 'postgres.lab-candidate-r8.svc.cluster.local' or url.port != 5432:
        raise ValueError('unexpected Policy database destination')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = dict(trial_support.ops.ENV)
    log = (bundle / 'evidence/port-forward.log').open('a')
    proc = subprocess.Popen(['kubectl', '-n', 'lab-candidate-r8', 'port-forward',
                             'pod/postgres-0', f'{port}:5432', '--address=127.0.0.1'],
                            env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError('private database forwarding stopped')
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=.2):
                    break
            except OSError:
                time.sleep(.05)
        else:
            raise TimeoutError('private database forwarding did not start')
        env['LAB_POLICY_DATABASE_URL'] = urllib.parse.urlunsplit(url._replace(
            netloc=url.netloc.rsplit('@', 1)[0] + f'@127.0.0.1:{port}'))
        binary = ROOT / 'target/prepare-policy-r34k/tools/lab-policy-home-migrate'

        def call(command, *extra):
            if command not in ('plan', 'status', 'begin', 'switch', 'abort'):
                raise ValueError('unsupported admin migration command')
            result = subprocess.run([str(binary), command, '--owner', OWNER, '--actor', OWNER, *extra],
                                    env=env, capture_output=True, text=True, timeout=20)
            if result.returncode:
                # Keep diagnostics private; never echo a possible connection URI.
                (bundle / 'evidence/cli-error.log').write_text(result.stderr)
                raise RuntimeError('migration CLI failed; inspect private evidence/cli-error.log')
            return json.loads(result.stdout)
        yield call
    finally:
        try:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=8)
        finally:
            log.close()


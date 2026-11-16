#!/usr/bin/env python3
"""Observe the submitted R7 launcher and exercise its actual OIDC identities.

Protocol test only, not browser/TLS acceptance. Uses only successful CREATEs and
Popen objects from this invocation for fallback cleanup. Does not fix the worker.
"""
import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from unittest import mock
from urllib.parse import urlsplit
import uuid

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'services/lab-policy/scripts/candidate/run_candidate.py'


def main():
    out = ROOT / 'target/review-round7' / ('backend-' + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    spec = importlib.util.spec_from_file_location('submitted_candidate', SOURCE)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    original_psql, original_popen, original_write = worker.A.psql, subprocess.Popen, Path.write_text
    observations, owned, processes, state = [], set(), [], {}
    public_port = worker.A.port()
    public = f'http://127.0.0.1:{public_port}'

    def observe(case, passed, **evidence):
        observations.append({'case': case, 'passed': bool(passed), 'evidence': evidence})

    def psql_capture(dsn, sql):
        result = original_psql(dsn, sql)
        match = re.fullmatch(r'CREATE DATABASE (r7(?:coder|policy)_[0-9a-f]{6})', sql)
        if match:
            owned.add(match.group(1))
            if 'coder_' in match.group(1):
                state['coder_db'] = match.group(1)
        return result

    def popen_capture(argv, *a, **kw):
        proc = original_popen(argv, *a, **kw)
        if isinstance(argv, list):
            component = ('coder' if str(argv[0]) == str(worker.A.CODER_BIN) else
                         'keycloak' if str(argv[0]).endswith('/kc/bin/kc.sh') else
                         'policy' if str(argv[0]).endswith('/lab-policy') else None)
            if component:
                processes.append((component, proc))
            if component == 'policy':
                state['policy_access_url'] = kw.get('env', {}).get('LAB_POLICY_CODER_ACCESS_URL')
            if component == 'coder':
                config = argv[argv.index('--global-config') + 1] if '--global-config' in argv else None
                state['coder_config'] = config
                state['startup_sigterm_handler'] = signal.getsignal(signal.SIGTERM)
        return proc

    def check_oidc(handoff, fixtures):
        class Proxy(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def forward(self):
                if self.path.startswith('/lab/'):
                    body = b'<html>Protocol observation only</html>'
                    self.send_response(200)
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                target = urlsplit(handoff['coder_api_origin'])
                connection = http.client.HTTPConnection(target.hostname, target.port, timeout=20)
                headers = {k: v for k, v in self.headers.items() if k.lower() not in ('host', 'connection')}
                payload = self.rfile.read(int(self.headers.get('Content-Length', '0')))
                try:
                    connection.request(self.command, self.path, body=payload, headers=headers)
                    upstream = connection.getresponse()
                    body = upstream.read()
                    self.send_response(upstream.status)
                    for key, value in upstream.getheaders():
                        if key.lower() not in ('connection', 'transfer-encoding', 'content-length'):
                            self.send_header(key, value)
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                finally:
                    connection.close()

            do_GET = forward
            do_POST = forward

        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(('127.0.0.1', public_port))
                available = True
            except OSError:
                available = False
        observe('ready-handoff-releases-public-port-for-w4', available)
        proxy = None
        if available:
            proxy = ThreadingHTTPServer(('127.0.0.1', public_port), Proxy)
            threading.Thread(target=proxy.serve_forever, daemon=True).start()
        else:
            preview = subprocess.run([
                '/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin/node',
                str(ROOT / 'web/lab-portal/integration/identity-preview.mjs'),
                '--handoff', str(Path(state['run_dir']) / 'handoff.json'),
                '--dist', str(ROOT / 'target/review-round7/portal-identity-build'),
            ], capture_output=True, text=True, timeout=10)
            state['w4_preview_start'] = {'exit': preview.returncode, 'error': preview.stderr.strip()[-180:]}
        try:
            db = state['coder_db']
            query = "SELECT jsonb_agg(jsonb_build_object('id',id,'username',username,'login_type',login_type)) FROM users WHERE username IN ('member','labadmin')"
            users = json.loads(original_psql(worker.A.DSN_BASE + '/' + db + '?sslmode=disable', query))
            observe('synthetic-portal-identities-are-oidc', len(users) == 2 and all(u['login_type'] == 'oidc' for u in users), users=users)
            for user in fixtures['users']:
                jar = worker.A.new_jar()
                status, _, body, opener = worker.A.browser_login(
                    public + '/api/v2/users/oidc/callback?redirect=%2Flab%2F', jar,
                    username=user['username'], password=user['password'])
                st, _, me_text, _ = worker.A.http('GET', handoff['coder_api_origin'] + '/api/v2/users/me', opener=opener)
                me = json.loads(me_text) if st == 200 else {}
                try:
                    error = json.loads(body)
                    detail = {k: error.get(k) for k in ('message', 'detail')}
                except ValueError:
                    detail = {'incorrect_login_type': 'Incorrect login type' in body}
                observe(user['alias'] + '-actual-oidc-authenticates-original-uuid', st == 200 and me.get('id') == user['coder_user_id'], callback_status=status, me_status=st, error=detail)
                lab_st, _, lab_body, _ = worker.A.http('GET', handoff['policy_public_origin'] + '/api/v2/lab/platform/me', opener=opener)
                lab = json.loads(lab_body) if lab_st == 200 else {}
                subject = lab.get('subject', {})
                observe(user['alias'] + '-fresh-oidc-lab-uuid-and-role', lab_st == 200 and subject.get('coder_user_id') == user['coder_user_id'] and subject.get('is_admin') is user['lab_admin'], status=lab_st, role=subject.get('is_admin'))
            idp = urlsplit(handoff['idp_issuer'])
            realm = idp.path.rsplit('/', 1)[1]
            admin = worker.A.KC(f'{idp.scheme}://{idp.netloc}', 'admin', 'admin-password')
            admin.login()
            realm_st, realm_body = admin.call('GET', '/realms/' + realm)
            realm_data = json.loads(realm_body) if realm_st == 200 else {}
            observe('candidate-idp-default-language-is-chinese', realm_data.get('internationalizationEnabled') is True and str(realm_data.get('defaultLocale', '')).startswith('zh'), enabled=realm_data.get('internationalizationEnabled'), default_locale=realm_data.get('defaultLocale'))
            observe('identity-only-config-does-not-invent-tls-origin', not state.get('policy_access_url') or state['policy_access_url'] == handoff['public_origin'], configured_access=state.get('policy_access_url'), public_origin=handoff['public_origin'])
            config = Path(state['coder_config'])
            run = Path(state['run_dir'])
            observe('coder-private-files-belong-to-candidate-run', config.is_relative_to(run), config_parent_mode=oct(config.parent.stat().st_mode & 0o777), under_this_run=config.is_relative_to(run))
            observe('sigterm-is-handled-during-startup', callable(state.get('startup_sigterm_handler')))
        finally:
            if proxy is not None:
                proxy.shutdown()
                proxy.server_close()

    def write_capture(path, *a, **kw):
        result = original_write(path, *a, **kw)
        if path.name == 'results.json' and path.parent == worker.A.OUT:
            state['run_dir'] = str(path.parent)
            check_oidc(json.loads((path.parent / 'handoff.json').read_text()), json.loads((path.parent / 'browser-fixtures.json').read_text()))
        return result

    worker.A.psql = psql_capture
    code, error = None, None
    with os.fdopen(os.open(out / 'private-run.log', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as log:
        try:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log), \
                 mock.patch.object(subprocess, 'Popen', side_effect=popen_capture), \
                 mock.patch.object(Path, 'write_text', autospec=True, side_effect=write_capture), \
                 mock.patch.object(sys, 'argv', [str(SOURCE), '--self-check', '--public-origin', public]):
                code = worker.main()
        except Exception as exc:
            error = type(exc).__name__
    time.sleep(1)
    live = [name for name, proc in processes if proc.poll() is None]
    observe('normal-return-reaps-all-owned-children', not live, live_components=live)
    fallback = bool(live)
    for _, proc in processes:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
    db_left = []
    for name in owned:
        exists = original_psql(worker.A.DSN_BASE + '/postgres?sslmode=disable', "SELECT EXISTS(SELECT 1 FROM pg_database WHERE datname='" + name + "')") == 't'
        if exists:
            fallback = True
            db_left.append(name)
            original_psql(worker.A.DSN_BASE + '/postgres?sslmode=disable', 'DROP DATABASE ' + name + ' WITH (FORCE)')
    observe('normal-return-drops-own-databases', not db_left, remaining_owned_count=len(db_left))
    result = {'source_sha256': hashlib.sha256(SOURCE.read_bytes()).hexdigest(), 'worker_exit': code, 'error_type': error,
              'worker_cases': worker.RESULTS, 'observations': observations, 'candidate_run': state.get('run_dir'),
              'w4_preview_start': state.get('w4_preview_start'),
              'coordinator_fallback_cleanup': fallback}
    with os.fdopen(os.open(out / 'review.json', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps({'out': str(out), 'worker_exit': code, 'worker_passed': sum(c['passed'] for c in worker.RESULTS),
                      'independent_passed': sum(c['passed'] for c in observations), 'independent_failed': sum(not c['passed'] for c in observations), 'error_type': error, 'fallback_cleanup': fallback}))
    return 0 if not error and code == 0 and all(o['passed'] for o in observations) else 1


if __name__ == '__main__':
    sys.exit(main())

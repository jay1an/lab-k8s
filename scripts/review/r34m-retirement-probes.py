#!/usr/bin/env python3
"""Probe new R34M operator paths only, using owned files and fake/loopback HTTP."""
import argparse
import contextlib
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import ssl
import sys
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import patch
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[2]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--w1', type=Path, default=Path('/home/jay1an/coder/worktrees/w1-platform-storage'))
    parser.add_argument('--w2', type=Path, default=Path('/home/jay1an/coder/worktrees/w2-round6-auth-evidence'))
    args = parser.parse_args()
    h = module('r34m_host', args.w1 / 'deploy/candidate-artifacts/legacy-nas-r34/host/host_retire.py')
    m = module('r34m_member', args.w2 / 'deploy/candidate-artifacts/legacy-nas-r34/member_retirement.py')
    out = ROOT / 'target/review-r34m'
    out.mkdir(parents=True, mode=0o700, exist_ok=True)
    results = []

    def record(name, passed, **evidence):
        row = {'name': name, 'passed': bool(passed), **evidence}
        results.append(row)
        print(json.dumps(row), flush=True)

    with tempfile.TemporaryDirectory(dir=out) as directory:
        d = Path(directory)

        def mapping(label, admin_present, discover=False):
            lh, nfs = d / (label + '-lh.json'), d / (label + '-nfs.json')
            users = {'other': {'keep': 'unchanged'}}
            if admin_present:
                users[h.ADMIN] = {'binding': {}}
            lh.write_text(json.dumps({'version': 1, 'users': users}))
            nfs.write_text(json.dumps({'version': 1, 'users': {h.ADMIN: {'binding': {}}, 'other': {'keep': 'unchanged'}}}))
            calls = []

            def command(argv, **kwargs):
                calls.append(argv)
                value = 'lab-control-01\n' if argv[0] == 'hostname' else 'registry:' + str(nfs) + '\n'
                return SimpleNamespace(returncode=0, stdout=value, stderr='')

            error = None
            with patch.object(h.os, 'geteuid', return_value=0), patch.object(h.subprocess, 'run', side_effect=command):
                try:
                    h.observe_execute(SimpleNamespace(registry_longhorn=str(lh), registry_nfs=None if discover else str(nfs),
                                                      nfs_unit='lab-storage-observer-nfs.service', host='lab-control-01'))
                except Exception as exc:
                    error = type(exc).__name__
            restarts = [v[-1] for v in calls if v[:2] == ['systemctl', 'restart']]
            return error, restarts

        error, _ = mapping('new-admin', False)
        record('observer-execute-adds-previously-unregistered-admin', error is None, exception=error)
        error, _ = mapping('discover', True, discover=True)
        record('observer-execute-uses-discovered-NFS-path', error is None, exception=error)
        error, restarts = mapping('reload', True)
        record('observer-reloads-Longhorn-credential-snapshot', error is None and 'lab-storage-observer-longhorn.service' in restarts,
               restarted_units=restarts)

        evidence = {key: True for key in h.EVIDENCE}
        ep = d / 'ready.json'
        actual = '/data/lab-storage-platform/users/' + h.ADMIN.replace('-', '') + '/home'
        evidence.update(delete_whitelist=[actual], stop_units=['lab-nas-legacy-address.service'])
        ep.write_text(json.dumps(evidence))
        plan = h.retire_plan(SimpleNamespace(evidence=str(ep)))
        record('retire-accepts-the-real-approved-admin-source', plan['allowed'], reason=plan.get('reason'))
        evidence['delete_whitelist'] = ['/data/lab-storage-platform/users/' + h.ADMIN +
                                        '/../0a985f29705f46bbbf6dcaf0e8915d62/home']
        ep.write_text(json.dumps(evidence))
        plan = h.retire_plan(SimpleNamespace(evidence=str(ep)))
        record('retire-refuses-traversal-to-protected-user', not plan['allowed'], allowed=plan['allowed'])

        source, target = d / 'unapproved-source', d / 'unapproved-target'
        source.mkdir()
        (source / 'owned-fixture.txt').write_text('benign fixture only')
        rejected = False
        with patch.object(h.os, 'geteuid', return_value=0):
            try:
                h.archive_execute(SimpleNamespace(source=str(source), target=str(target), host='lab-control-01'))
            except (Exception, SystemExit):
                rejected = True
        record('archive-execute-refuses-unapproved-source-and-target', rejected,
               fixture_was_copied=(target / 'owned-fixture.txt').exists())

        snapshot = {'coder': {'id': m.TARGET['coder_user_id'], 'username': 'r8-member', 'email': 'fixture@example.invalid', 'is_admin': False,
                    'roles': [], 'workspaces': [{'id': m.TARGET['workspace_id'], 'owner_id': m.TARGET['coder_user_id'], 'status': 'stopped'}]},
                    'policy': {'uid': 10001, 'gid': 10001, 'reservation': {'id': m.TARGET['reservation_id'], 'state': 'RELEASED'}},
                    'keycloak': {'id': 'fc9983e4-92b3-404b-8ea4-90bb8b063793', 'username': 'r8-member', 'email': 'fixture@example.invalid', 'realm': 'lab-candidate'},
                    'pods': [], 'controllers': []}

        class TokenReply:
            def __enter__(self): return self
            def __exit__(self, *exc): return False
            def read(self): return b'{"access_token":"fixture-only"}'

        @contextlib.contextmanager
        def maintenance(_):
            yield 'fixture-only'

        def execute_case(label, initial, fail_idp=False):
            sp, cp = d / (label + '.json'), d / (label + '-checkpoint.json')
            sp.write_text(json.dumps(initial))
            events = []
            flags = {'workspace_deleted': False, 'coder_deleted': False, 'coder_suspended': False, 'idp_fail': fail_idp}

            def transport(self, url, method='GET', body=None, token=None, session=False):
                path = urllib.parse.urlsplit(url).path
                events.append([method, path])
                if method == 'POST' and path.endswith('/builds'):
                    if flags['workspace_deleted']:
                        raise m.Refused('fixture: workspace already deleted')
                if method == 'GET' and '/workspaces/' in path:
                    return {'id': m.TARGET['workspace_id'], 'owner_id': m.TARGET['coder_user_id'], 'latest_build': {'status': 'stopped'}}
                if method == 'DELETE' and '/api/v2/workspaces/' in path:
                    flags['workspace_deleted'] = True
                if method == 'PUT' and path.endswith('/status/suspend'):
                    flags['coder_suspended'] = True
                if method == 'DELETE' and path == '/api/v2/users/' + m.TARGET['coder_user_id']:
                    flags['coder_deleted'] = True
                if method == 'GET' and path == '/admin/realms/lab-candidate/users':
                    return [initial['keycloak']]
                if method == 'DELETE' and path.startswith('/admin/realms/') and flags['idp_fail']:
                    flags['idp_fail'] = False
                    raise m.Refused('fixture: first IdP deletion failed')
                return {}

            env = {'R34_OPERATOR_ACK': 'DELETE-R8-MEMBER', 'LAB_CODER_PUBLIC_URL': 'https://coder-candidate.lab.internal',
                   'LAB_POLICY_ADMIN_URL': 'https://coder-candidate.lab.internal', 'LAB_POLICY_ADMIN_TOKEN': 'fixture-only',
                   'LAB_IDP_INTERNAL_URL': 'http://127.0.0.1:1', 'LAB_IDP_ADMIN_USER': 'fixture', 'LAB_IDP_ADMIN_PASSWORD': 'fixture-only'}
            argv = ['member_retirement.py', 'execute', '--snapshot', str(sp), '--checkpoint', str(cp),
                    '--ca', '/etc/ssl/certs/ca-certificates.crt', '--bundle', str(d)]

            def invoke():
                with patch.dict(os.environ, env), patch.object(sys, 'argv', argv), \
                     patch.object(m, 'trial_support_module', return_value=SimpleNamespace(maintenance=maintenance)), \
                     patch.object(m.LiveClients, '_json', transport), patch.object(m.urllib.request, 'urlopen', return_value=TokenReply()), \
                     contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    return m.main()

            first = invoke()
            second = invoke() if fail_idp else None
            state = json.loads(cp.read_text()) if cp.exists() else {}
            return first, second, state, events, flags

        running = copy.deepcopy(snapshot)
        running['coder']['workspaces'][0]['status'] = 'running'
        running['policy']['reservation']['state'] = 'COMMITTED'
        running['controllers'] = [{'name': 'coder-' + m.TARGET['workspace_id'], 'replicas': 1,
                                   'namespace': 'coder-u-' + m.TARGET['coder_user_id']}]
        code, _, _, events, _ = execute_case('real-initial-state', running)
        stopped = any(method == 'POST' and path.endswith('/builds') for method, path in events)
        record('member-starts-official-stop-from-real-initial-state', stopped, exit=code, official_stop_called=stopped)
        code, _, state, _, flags = execute_case('completion', snapshot)
        record('member-COMPLETE-requires-Coder-revocation-and-user-delete', flags['coder_deleted'] and flags['coder_suspended'],
               exit=code, checkpoint_complete=state.get('complete'), Coder_user_deleted=flags['coder_deleted'], Coder_user_suspended=flags['coder_suspended'])
        _, second, state, _, _ = execute_case('resume', snapshot, fail_idp=True)
        record('member-resumes-after-workspace-delete-and-IdP-failure', second == 0 and state.get('complete'), second_exit=second)
        member = copy.deepcopy(snapshot)
        member['coder']['roles'] = [{'name': 'member'}]
        sp = d / 'plain-role.json'
        sp.write_text(json.dumps(member))
        error = None
        try:
            m.plan(sp)
        except Exception as exc:
            error = str(exc)
        record('ordinary-Coder-member-role-is-not-admin', error is None, refusal=error)

    hit = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self):
            if self.path == '/redirect':
                self.send_response(302)
                self.send_header('Location', f'http://127.0.0.1:{sink.server_port}/sink')
                self.end_headers()
            else:
                hit.append(bool(self.headers.get('Authorization')))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{}')
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    sink = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threads = [threading.Thread(target=x.serve_forever, daemon=True) for x in (server, sink)]
    for thread in threads:
        thread.start()
    try:
        client = m.LiveClients(snapshot, '/etc/ssl/certs/ca-certificates.crt')
        client._json(f'http://127.0.0.1:{server.server_port}/redirect', token='fixture-only')
    except Exception:
        pass
    finally:
        for x in (server, sink):
            x.shutdown()
            x.server_close()
        for thread in threads:
            thread.join(timeout=3)
    record('API-redirect-does-not-forward-authorization', not any(hit), redirected_authorization_received=any(hit))
    report = {'synthetic_only': True, 'real_root': False, 'production_writes': False,
              'passed': sum(x['passed'] for x in results), 'failed': sum(not x['passed'] for x in results), 'results': results}
    (out / 'probes.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'passed': report['passed'], 'failed': report['failed']}))
    return int(report['failed'] != 0)


if __name__ == '__main__':
    raise SystemExit(main())

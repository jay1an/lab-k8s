#!/usr/bin/env python3
"""Observe submitted C2 requests and owned DB state without repairing the worker.

Runs official Coder on loopback. All SQL observations are reads of the random
database whose successful CREATE was observed in this invocation. Optional
DROP fault injection exercises the real worker's successful-return cleanup path.
"""
import argparse
import contextlib
import hashlib
import importlib.util
import inspect
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from unittest import mock
from urllib.parse import urlsplit
import uuid

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker-script', type=Path, default=ROOT / 'services/lab-policy/scripts/experiment/auth5_scopes.py')
    parser.add_argument('--inject-drop-failure', action='store_true')
    parser.add_argument('--inject-misleading-500', action='store_true', help='Replace only observed RO 500 bodies with a non-authorization error containing the substring')
    parser.add_argument('--inject-setup-failure', action='store_true', help='Fail tf directory creation after successful owned CREATE DATABASE')
    args = parser.parse_args()
    if sum((args.inject_drop_failure, args.inject_misleading_500, args.inject_setup_failure)) > 1:
        parser.error('Run each injected fault separately so one failure cannot mask another.')
    source = args.worker_script.resolve()
    out = ROOT / 'target/review-round6-auth-finish' / ('c2-' + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    sys.path.insert(0, str(source.parent))
    spec = importlib.util.spec_from_file_location('submitted_scopes', source)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    worker.A.OUT = out
    worker.A.DSN_BASE = 'postgres://labpolicy@127.0.0.1:55432'
    original_http, original_psql = worker.A.http, worker.A.psql
    original_wait, original_popen, original_mkdir = worker.M.wait_job, subprocess.Popen, Path.mkdir
    signature = inspect.signature(original_http)
    state, tokens, rows, observations, processes, owned = {}, {}, [], [], [], set()
    injected = []

    def observe(case, passed, **evidence):
        observations.append({'case': case, 'passed': bool(passed), 'evidence': evidence})

    def private(name, value):
        with os.fdopen(os.open(out / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
            json.dump(value, stream, indent=2)

    def psql_capture(dsn, sql):
        if args.inject_drop_failure and sql.startswith('DROP DATABASE'):
            match = re.search(r'auth5sc_[0-9a-f]{6}', sql)
            if match and match.group(0) in owned:
                injected.append(match.group(0))
                raise RuntimeError('coordinator injected owned-database DROP failure')
        result = original_psql(dsn, sql)
        match = re.fullmatch(r'CREATE DATABASE (auth5sc_[0-9a-f]{6})', sql)
        if match:
            owned.add(match.group(1))
            state['db'] = match.group(1)
        return result

    def snapshot():
        selects = {
            'workspaces': 'SELECT id,owner_id,template_id,name,deleted FROM workspaces',
            'builds': 'SELECT id,workspace_id,template_version_id,job_id,build_number,transition FROM workspace_builds',
            'parameters': 'SELECT workspace_build_id,name,value FROM workspace_build_parameters',
            'templates': 'SELECT id,name,description,active_version_id,deleted FROM templates',
            'versions': 'SELECT id,template_id,name,job_id FROM template_versions',
            'users': 'SELECT id,username,email,name,status,deleted FROM users',
        }
        result = {}
        for name, select in selects.items():
            sql = "SELECT COALESCE(jsonb_agg(to_jsonb(q) ORDER BY to_jsonb(q)::text),'[]'::jsonb) FROM (" + select + ') q'
            result[name] = json.loads(original_psql(worker.A.DSN_BASE + '/' + state['db'] + '?sslmode=disable', sql))
        return result

    def view(wid):
        st, _, text, _ = original_http('GET', state['base'] + '/api/v2/workspaces/' + wid, token=state['all'])
        data = json.loads(text) if st == 200 else {}
        build = data.get('latest_build', {})
        params = {}
        if build.get('id'):
            pst, _, text, _ = original_http('GET', state['base'] + '/api/v2/workspacebuilds/' + build['id'] + '/parameters', token=state['all'])
            if pst == 200:
                params = {p['name']: p['value'] for p in json.loads(text)}
        return {'http': st, 'id': data.get('id'), 'name': data.get('name'), 'status': build.get('status'), 'build_id': build.get('id'), 'params': params}

    def classify(method, path, body):
        if method == 'POST' and path.endswith('/workspaces'):
            return 'create-workspace'
        if method == 'POST' and path.endswith('/builds'):
            return 'resize' if body.get('rich_parameter_values') else body['transition']
        if method == 'PATCH' and '/workspaces/' in path:
            return 'rename'
        if path.endswith('/profile'):
            return 'profile'
        if method == 'PATCH' and '/templates/' in path:
            return 'template-meta'
        return 'create-template' if path.endswith('/templates') else 'create-user'

    def effect(row):
        current = snapshot()
        op, body = row['operation'], row['_body']
        if op in ('start', 'stop', 'resize', 'delete', 'rename', 'create-workspace'):
            wid = row.get('workspace_id')
            actual = view(wid) if wid else {}
            row['all_view'] = actual
            if op == 'delete':
                return actual.get('http') in (404, 410) and any(w['id'] == wid and w['deleted'] for w in current['workspaces'])
            if op == 'rename':
                return actual.get('name') == body['name']
            if op == 'resize':
                return actual.get('status') == 'running' and actual.get('params', {}).get('cpu') == '6'
            return actual.get('status') == ('stopped' if op == 'stop' else 'running')
        if op == 'profile':
            return any(u['id'] == row['path'].split('/')[4] and u['name'] == body['name'] for u in current['users'])
        if op == 'template-meta':
            return any(t['id'] == row['path'].split('/')[4] and t['description'] == body['description'] for t in current['templates'])
        if op == 'create-template':
            return any(t['name'] == body['name'] and t['active_version_id'] == body['template_version_id'] for t in current['templates'])
        return any(u['username'] == body['username'] and u['email'] == body['email'] for u in current['users'])

    def http_capture(*a, **kw):
        bound = signature.bind(*a, **kw)
        request = bound.arguments
        method, url = request['method'], request['url']
        path, body = urlsplit(url).path, request.get('json_body') or {}
        key = request.get('token') or (request.get('headers') or {}).get('Coder-Session-Token')
        token_info = tokens.get(key, {})
        fingerprint = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        row = None
        if method in ('POST', 'PUT', 'PATCH', 'DELETE') and token_info.get('kind') == 'ro':
            op = classify(method, path, body)
            row = {'operation': op, 'method': method, 'path': path, 'body_sha256': fingerprint,
                   'owner': token_info['owner'], 'before': snapshot(), '_body': body}
            match = re.fullmatch(r'/api/v2/workspaces/([0-9a-f-]{36})(?:/builds)?', path)
            if match:
                row['workspace_id'] = match.group(1)
                row['before_view'] = view(match.group(1))
            rows.append(row)
        result = original_http(*a, **kw)
        st, final, text, response_headers = result
        if row is not None and st == 500 and args.inject_misleading_500:
            text = json.dumps({'message': 'database failure; diagnostics mention rbac: forbidden', 'detail': 'database connection unavailable'})
            result = (st, final, text, response_headers)
        if method == 'POST' and path.endswith('/keys/tokens') and st == 201:
            owner = path.split('/')[4]
            scopes = body.get('scopes')
            kind = 'all' if scopes == ['all'] else ('ro' if body.get('token_name') == 'ro' else 'member-ro')
            tokens[json.loads(text)['key']] = {'kind': kind, 'owner': owner, 'scopes': scopes, 'lifetime': body.get('lifetime')}
            if kind == 'all':
                state.update(all=json.loads(text)['key'], base=url.rsplit('/api/v2', 1)[0])
        if row is not None:
            row.update(ro_status=st, after_ro=snapshot())
            parsed = json.loads(text) if text else {}
            row['ro_error'] = {k: parsed.get(k) for k in ('message', 'detail')}
            row['unchanged'] = row['before'] == row['after_ro']
            allowed_details = {
                'unauthorized: rbac: forbidden',
                'execute transaction: update template metadata: unauthorized: rbac: forbidden',
            }
            row['denied'] = st in (403, 404) or (st == 500 and parsed.get('detail') in allowed_details)
        if method in ('POST', 'PUT', 'PATCH', 'DELETE') and token_info.get('kind') == 'all':
            matches = [r for r in rows if (r['method'], r['path'], r['body_sha256']) == (method, path, fingerprint) and 'all_status' not in r]
            if matches:
                row = matches[-1]
                row.update(all_status=st, same_owner=token_info['owner'] == row['owner'])
                parsed = json.loads(text) if text else {}
                if row['operation'] == 'create-workspace':
                    row['workspace_id'] = parsed.get('id')
                build = parsed.get('latest_build', parsed)
                job = build.get('job', {})
                if job.get('id'):
                    row['job_id'] = job['id']
                else:
                    row['all_effect'] = effect(row)
        return result

    def wait_capture(*a, **kw):
        result = original_wait(*a, **kw)
        for row in rows:
            if row.get('job_id') == result.get('id'):
                row['job_status'] = result.get('status')
                row['all_effect'] = result.get('status') == 'succeeded' and effect(row)
        return result

    def popen_capture(argv, *a, **kw):
        proc = original_popen(argv, *a, **kw)
        if isinstance(argv, list) and str(argv[0]) == str(worker.A.CODER_BIN):
            processes.append(proc)
            observe('coder-uses-private-config-and-cache', '--global-config' in argv and str(out / 'coder-config') in argv and kw.get('env', {}).get('CODER_CACHE_DIRECTORY') == str(out / 'coder-cache'))
        return proc

    def mkdir_capture(path, *a, **kw):
        if args.inject_setup_failure and path == out / 'tf':
            raise OSError('coordinator injected fixture setup failure')
        return original_mkdir(path, *a, **kw)

    worker.A.http, worker.A.psql, worker.M.wait_job = http_capture, psql_capture, wait_capture
    code, error = None, None
    with os.fdopen(os.open(out / 'private-run.log', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as log:
        try:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log), mock.patch.object(subprocess, 'Popen', side_effect=popen_capture), mock.patch.object(Path, 'mkdir', autospec=True, side_effect=mkdir_capture):
                code = worker.main()
        except Exception as exc:
            error = type(exc).__name__
    fallback = False
    for proc in processes:
        if proc.poll() is None:
            fallback = True
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
    for db in owned:
        present = original_psql(worker.A.DSN_BASE + '/postgres?sslmode=disable', "SELECT EXISTS (SELECT 1 FROM pg_database WHERE datname='" + db + "')") == 't'
        if present:
            fallback = True
            original_psql(worker.A.DSN_BASE + '/postgres?sslmode=disable', 'DROP DATABASE ' + db + ' WITH (FORCE)')
    if not args.inject_setup_failure:
        observe('ten-distinct-write-operations', len(rows) == 10 and len({r['operation'] for r in rows}) == 10, count=len(rows))
    for row in rows:
        op = row['operation']
        before = row.get('before_view', {})
        if op in ('start', 'resize'):
            precondition = before.get('status') == 'stopped'
        elif op == 'stop':
            precondition = before.get('status') == 'running'
        elif op in ('rename', 'delete'):
            precondition = before.get('http') == 200
        elif op == 'create-template':
            precondition = any(v['id'] == row['_body']['template_version_id'] and v['template_id'] is None for v in row['before']['versions'])
        else:
            precondition = True
        if args.inject_misleading_500 and op in ('rename', 'profile', 'template-meta'):
            case_names = {
                'rename': 'C2-rename-RO-denied-500-rbac',
                'profile': 'C2-profile-RO-denied',
                'template-meta': 'C2-template-meta-RO-denied',
            }
            case = next((c for c in worker.RESULTS if c['case'] == case_names[op]), {})
            observe(op + '-rejects-non-authorization-500-at-real-caller', not row.get('denied') and case.get('passed') is False,
                    worker_case_passed=case.get('passed'), detail=row.get('ro_error', {}).get('detail'))
        else:
            observe(op + '-valid-unchanged-denial-and-identical-all-success', precondition and row.get('denied') and row.get('unchanged') and row.get('same_owner') and row.get('all_status') in (200, 201, 204) and row.get('all_effect'), precondition=precondition, ro_status=row.get('ro_status'), all_status=row.get('all_status'), unchanged=row.get('unchanged'), all_effect=row.get('all_effect'))
        row.pop('_body', None)
    token_rows = list(tokens.values())
    ro = next((t for t in token_rows if t['kind'] == 'ro'), {})
    all_token = next((t for t in token_rows if t['kind'] == 'all'), {})
    member = next((t for t in token_rows if t['kind'] == 'member-ro'), {})
    if args.inject_setup_failure:
        observe('setup-fault-occurs-after-owned-create', bool(owned) and error == 'OSError')
        observe('setup-failure-cleans-owned-db-before-fallback', not fallback)
    else:
        observe('same-owner-exact-scope-and-lifetime-controls', ro.get('owner') == all_token.get('owner') and ro.get('owner') != member.get('owner') and ro.get('scopes') == member.get('scopes') == ['workspace:read', 'template:read', 'user:read'] and all_token.get('scopes') == ['all'] and all(t['lifetime'] == 3600000000000 for t in token_rows), tokens=token_rows)
    if args.inject_drop_failure:
        observe('real-entrypoint-reports-drop-failure', bool(injected) and code == 1 and bool(worker.RESULTS) and all(c['passed'] for c in worker.RESULTS), injected_count=len(injected), worker_exit=code, business_cases_failed=sum(not c['passed'] for c in worker.RESULTS))
    elif not args.inject_setup_failure:
        observe('normal-run-cleans-own-process-and-database', not fallback)
    if not args.inject_setup_failure:
        observe('private-result-and-log-permissions', all((out / f).is_file() and (out / f).stat().st_mode & 0o777 == 0o600 for f in ('results.json', 'coderd.log')) and out.stat().st_mode & 0o777 == 0o700)
    if args.inject_setup_failure:
        expected_exit = error == 'OSError'
    elif args.inject_misleading_500:
        expected_exit = not error and code == 1 and sum(not c['passed'] for c in worker.RESULTS) == 3
        observe('misleading-500-fails-three-actual-cases-and-main', expected_exit)
    else:
        expected_exit = not error and (code == 1 if args.inject_drop_failure else code == 0)
    result = {'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(), 'worker_exit': code, 'error_type': error,
              'worker_passed': sum(c['passed'] for c in worker.RESULTS), 'worker_failed': sum(not c['passed'] for c in worker.RESULTS),
              'observations': observations, 'matrix': rows, 'coordinator_fallback_cleanup': fallback,
              'injected_drop_failure': args.inject_drop_failure, 'injected_misleading_500': args.inject_misleading_500, 'injected_setup_failure': args.inject_setup_failure}
    private('review.json', result)
    print(json.dumps({'out': str(out), 'worker_exit': code, 'worker_passed': result['worker_passed'], 'worker_failed': result['worker_failed'],
                      'independent_passed': sum(c['passed'] for c in observations), 'independent_failed': sum(not c['passed'] for c in observations), 'error_type': error, 'fallback_cleanup': fallback}))
    return 0 if expected_exit and all(c['passed'] for c in observations) else 1


if __name__ == '__main__':
    sys.exit(main())

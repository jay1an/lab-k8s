#!/usr/bin/env python3
"""Exercise release reconstruction and the actual shipped static configuration.

Only owned directories/processes and loopback HTTP are used. The nginx probe
uses an available user-space binary; it does not claim to run the final image.
"""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import shlex
import socket
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler
import uuid

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            result.update(chunk)
    return result.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--release', required=True, type=Path)
    ap.add_argument('--source', required=True, type=Path, help='Clean checkout for the packager source validation')
    ap.add_argument('--artifacts', required=True, type=Path, help='Previously verified R9 binaries/HTML/runtime inputs')
    ap.add_argument('--nginx', type=Path, default=ROOT / 'target/review-round6/nginx/root/usr/sbin/nginx')
    args = ap.parse_args()
    os.umask(0o077)
    release = args.release.resolve()
    manifest = json.loads((release / 'manifest.json').read_text())
    out = ROOT / 'target/review-round9f' / ('execution-' + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    rows = []

    def record(name, passed, actual, expected):
        row = dict(name=name, passed=bool(passed), actual=actual, expected=expected)
        rows.append(row); print(json.dumps(row), flush=True)

    def run(name, argv, **kw):
        p = subprocess.run([str(x) for x in argv], capture_output=True, text=True, timeout=120, **kw)
        (out / (name + '.stdout')).write_text(p.stdout); (out / (name + '.stderr')).write_text(p.stderr)
        return p

    # The entry actually runs; a file merely existing is insufficient.
    rebuilt = out / 'rebuilt'
    p = run('rebuild', ['python3', release / manifest['packager'], '--source', args.source.resolve(),
                       '--frozen-ref', manifest['frozenCodeRef'], '--artifacts', args.artifacts.resolve(), '--output', rebuilt])
    rebuilt_manifest = json.loads((rebuilt / 'manifest.json').read_text()) if (rebuilt / 'manifest.json').exists() else {}
    required = {'components', 'runtimePack', 'portal', 'operatorSteps', 'packager', 'toolchain'}
    missing = sorted(required - rebuilt_manifest.keys())
    record('rebuild-retains-complete-release-manifest', p.returncode == 0 and not missing,
           {'exit': p.returncode, 'missing_fields': missing}, 'the actual packager produces the complete release schema')
    if p.returncode == 0 and not missing:
        validated = run('rebuilt-validation', ['python3', ROOT / 'scripts/review/r9-release-probes.py', '--release', rebuilt])
        full_ok = validated.returncode == 0
    else:
        full_ok = False
    record('rebuilt-package-passes-release-checks', full_ok,
           {'validation_run': not missing and p.returncode == 0, 'passed': full_ok}, 'a newly reconstructed package passes the same 12 checks')

    steps = (release / manifest['operatorSteps']).read_text()
    snippets = re.findall(r"python3\s+-\s+<<\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?\s*\n(.*?)\n\1(?:\n|$)", steps, re.S)
    errors = []
    for _, code in snippets:
        try:
            ast.parse(code)
        except SyntaxError as exc:
            errors.append({'line': exc.lineno, 'error': exc.msg})
    shell_verifier = False
    for line in steps.splitlines():
        try:
            words = shlex.split(line.strip())
        except ValueError:
            continue
        if words and words[0] == 'sha256sum' and ('-c' in words or '--check' in words) and 'SHA256SUMS' in words:
            shell_verifier = True
    record('readme-checksum-command-valid', (bool(snippets) or shell_verifier) and not errors,
           {'python_snippets': len(snippets), 'shell_checksum_command': shell_verifier, 'syntax_errors': errors},
           'a documented standard checksum command exists or the Python verifier parses; no administrator command is executed')

    context = release / manifest['portal']['buildContext']
    submitted_conf = context / 'nginx.conf'
    metadata = json.loads((release / manifest['portal']['html'] / 'build-metadata.json').read_text())
    frozen_conf = subprocess.check_output(['git', '-C', str(args.source), 'show',
                                           manifest['frozenCodeRef'] + ':deploy/lab-portal-candidate/nginx.conf'])
    expected_conf_hash = hashlib.sha256(frozen_conf).hexdigest()
    record('portal-context-uses-reviewed-nginx', sha(submitted_conf) == expected_conf_hash == metadata['inputs']['nginx_conf_sha256'],
           {'shipped_sha256': sha(submitted_conf), 'reviewed_sha256': expected_conf_hash,
            'metadata_sha256': metadata['inputs']['nginx_conf_sha256']}, 'image context and HTML metadata agree with the frozen Git configuration')

    # Keep routing unchanged. Replace only runtime paths, logs and listener to
    # avoid system writes and avoid binding any deployed/service port.
    server_root = out / 'static'; server_root.mkdir()
    html = server_root / 'html'; shutil.copytree(context / 'html', html)
    shutil.copyfile(release / manifest['portal']['identityConfig'], html / 'identity-config.json')
    mime = server_root / 'mime.types'
    mime.write_text('types { text/html html; application/javascript js; text/css css; application/json json; }\n')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    conf = submitted_conf.read_text().replace('worker_processes auto', 'worker_processes 1')
    conf = conf.replace('/tmp/nginx.pid', str(server_root / 'nginx.pid')).replace('/etc/nginx/mime.types', str(mime))
    conf = conf.replace('/usr/share/nginx/html', str(html)).replace('listen 8080', 'listen 127.0.0.1:' + str(port))
    for name in ('client_body', 'proxy', 'fastcgi', 'uwsgi', 'scgi'):
        conf = conf.replace('/tmp/' + name, str(server_root / name))
    conf = re.sub(r'\berror_log\s+[^;]+;', 'error_log ' + str(server_root / 'error.log') + ' warn;', conf)
    if not re.search(r'\berror_log\s', conf):
        conf = 'error_log ' + str(server_root / 'error.log') + ' warn;\n' + conf
    conf = re.sub(r'\baccess_log\s+[^;]+;', 'access_log ' + str(server_root / 'access.log') + ';', conf)
    if not re.search(r'\baccess_log\s', conf):
        conf = conf.replace('http {', 'http { access_log ' + str(server_root / 'access.log') + ';', 1)
    test_conf = server_root / 'nginx.conf'; test_conf.write_text(conf)
    version = run('nginx-version', [args.nginx, '-v'])
    with (out / 'nginx-process.log').open('wb') as log:
        child = subprocess.Popen([str(args.nginx), '-p', str(server_root) + '/', '-c', str(test_conf), '-g', 'daemon off;'],
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    try:
        for _ in range(50):
            if child.poll() is not None:
                raise RuntimeError('Owned nginx did not start; inspect private process log')
            with socket.socket() as sock:
                if sock.connect_ex(('127.0.0.1', port)) == 0:
                    break
            time.sleep(.1)
        http = build_opener(ProxyHandler({}))
        js = next((html / 'assets').glob('*.js'))
        checks = [('html', '/lab/', 200, (html / 'index.html').read_bytes()),
                  ('javascript', '/lab/assets/' + js.name, 200, js.read_bytes()),
                  ('identity-config', '/lab/identity-config.json', 200, (html / 'identity-config.json').read_bytes()),
                  ('missing-asset', '/lab/assets/not-present.js', 404, None),
                  ('health', '/healthz', 200, b'ok')]
        for name, url, expected_status, expected in checks:
            try:
                with http.open('http://127.0.0.1:' + str(port) + url, timeout=5) as response:
                    status, content_type, body = response.status, response.headers.get('Content-Type'), response.read()
            except HTTPError as exc:
                status, content_type, body = exc.code, exc.headers.get('Content-Type'), exc.read()
            record('shipped-nginx-' + name, status == expected_status and (expected is None or body == expected),
                   {'status': status, 'content_type': content_type, 'index_instead_of_asset': body == (html / 'index.html').read_bytes() and name != 'html'},
                   'published prefix/resource contract returns the expected status and exact content')
    finally:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill(); child.wait()
    result = dict(release=str(release), rebuilt=str(rebuilt), rows=rows, passed=sum(r['passed'] for r in rows),
                  failed=sum(not r['passed'] for r in rows), cluster_write=False, tested_final_image=False,
                  nginx_version=(version.stderr or version.stdout).strip(),
                  substitutions='only owned paths/logs and loopback listener; routing unchanged')
    (out / 'review.json').write_text(json.dumps(result, indent=2))
    print(json.dumps({'out': str(out), 'passed': result['passed'], 'failed': result['failed']}))
    return 1 if result['failed'] else 0


if __name__ == '__main__':
    raise SystemExit(main())

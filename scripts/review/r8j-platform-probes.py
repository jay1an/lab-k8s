#!/usr/bin/env python3
"""Independent cross-component review. Local synthetic files/HTTP only; never kubectl apply."""
import copy
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tarfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler
import uuid
import yaml

ROOT = Path(__file__).resolve().parents[2]
os.umask(0o077)
OUT = ROOT / 'target/review-round8j' / ('platform-' + uuid.uuid4().hex[:8])
OUT.mkdir(parents=True, mode=0o700)
ROWS = []
LOCAL_HTTP = build_opener(ProxyHandler({}))


def run(name, argv, **kw):
    result = subprocess.run([str(a) for a in argv], cwd=ROOT, capture_output=True, text=True, timeout=60, **kw)
    (OUT / (name + '.stdout')).write_text(result.stdout)
    (OUT / (name + '.stderr')).write_text(result.stderr)
    return result


def write(name, value):
    target = OUT / name
    target.write_text(yaml.safe_dump(value, sort_keys=False))
    return target


def record(name, passed, actual, expected):
    row = dict(name=name, passed=bool(passed), actual=actual, expected=expected)
    ROWS.append(row)
    print(json.dumps(row), flush=True)


def documents(file):
    return [d for d in yaml.safe_load_all(Path(file).read_text()) if d]


pg = documents(ROOT / 'deploy/platform/new-pilot/postgres-candidate.yaml')
idp = documents(ROOT / 'deploy/candidate-config/identity/keycloak.yaml')
svc = next(d for d in pg if d['kind'] == 'Service')
idp_deploy = next(d for d in idp if d['kind'] == 'Deployment')
args = idp_deploy['spec']['template']['spec']['containers'][0]['args']
db_host = next(a.split('=', 1)[1] for a in args if a.startswith('--db-url-host='))
actual_host = svc['metadata']['name'] + '.' + svc['metadata']['namespace'] + '.svc.cluster.local'
record('postgres-service-matches-idp-database-host', actual_host == db_host,
       {'database_service': actual_host, 'idp_database_host': db_host}, 'identical service DNS')

# W1 must emit the values it validated, not a separate hardcoded YAML template.
home = json.loads((ROOT / 'deploy/platform/new-pilot/candidate.executable.example.json').read_text())
home['databaseStorage']['dataPath'] = '/data/lab-candidate-r8/probe-postgres'
home['databaseStorage']['backupPath'] = '/data/lab-candidate-r8/probe-backups'
src = write('home.yaml', home)
# W1 input format is JSON.
src = OUT / 'home.json'; src.write_text(json.dumps(home))
p = run('home-render', [sys.executable, 'deploy/platform/new-pilot/render_candidate.py', '--inputs', src,
                        '--output', OUT / 'home-plan.json', '--outdir', OUT / 'home-output'])
if p.returncode == 0:
    emitted = documents(OUT / 'home-output/postgres.yaml')
    paths = [d['spec']['local']['path'] for d in emitted if d['kind'] == 'PersistentVolume']
    wanted = [home['databaseStorage'][k] for k in ('dataPath', 'backupPath')]
    record('postgres-emission-consumes-validated-paths', sorted(paths) == sorted(wanted),
           {'validated': wanted, 'emitted': paths}, 'exact equality')
else:
    record('postgres-emission-consumes-validated-paths', False, {'exit': p.returncode}, 'valid input renders')

sys.path.insert(0, str(ROOT / 'services/lab-storage'))
from lab_storage.config import load as load_executor
try:
    load_executor(OUT / 'home-output/executor.json'); executor_valid = True
except (ValueError, OSError):
    executor_valid = False
record('home-executor-schema-positive', executor_valid, {'accepted': executor_valid}, 'existing executor accepts generated schema')

plan_home = copy.deepcopy(home)
for user in plan_home['users']:
    user.update(uid=None, project_id=None, registry_status='AWAITING_ROOT_READBACK')
plan_file = OUT / 'plan-only.json'; plan_file.write_text(json.dumps(plan_home))
p = run('plan-only', [sys.executable, 'deploy/platform/new-pilot/render_candidate.py', '--inputs', plan_file,
                      '--output', OUT / 'plan-only-output.json', '--outdir', OUT / 'plan-only-output'])
runtime_files = [name for name in ('storage.json', 'executor.json', 'acceptance.json', 'volumes.json', 'postgres.yaml')
                 if (OUT / 'plan-only-output' / name).exists()]
record('home-plan-only-emits-no-runtime-files', p.returncode == 3 and not runtime_files,
       {'exit': p.returncode, 'runtime_files_written': runtime_files}, 'exit 3 and plan only, without partial runnable output')

cfg = yaml.safe_load((ROOT / 'deploy/candidate-config/cluster-candidate.example.yaml').read_text())
for identity in cfg['identities']:
    identity['coder_user_id'] = str(uuid.uuid4())
cfg['identity_evidence'] = {'verified': True, 'verification_ref': 'synthetic-review-only'}
cfg['templates'] = {str(uuid.uuid4()): {'pool': 'cpu', 'version_id': str(uuid.uuid4()), 'publish': True,
                   'allowed_member_roles': ['member'], 'editable_by_members': False,
                   'helper': 'lab-policy-helper', 'admission': 'required'}}
cfg['activation'] = {'home_ready': True, 'admission_ready': True, 'namespace_ready': True,
                     'evidence_ref': 'synthetic-local-review-only', 'observed_at': '2026-11-16T11:00:00Z'}
activated = write('activated.yaml', cfg)
p = run('activation-ready', [sys.executable, 'deploy/candidate-config/cluster_inputs.py', activated,
                            '--render', OUT / 'activation-output'])
ready_file = (OUT / 'activation-output/activation_budget.sql').exists()
cfg['activation'] = {'home_ready': False, 'admission_ready': False, 'namespace_ready': False}
for spec in cfg['templates'].values():
    spec['publish'] = False
pending = write('pending.yaml', cfg)
p2 = run('activation-pending', [sys.executable, 'deploy/candidate-config/cluster_inputs.py', pending,
                              '--render', OUT / 'activation-output'])
stale_file = (OUT / 'activation-output/activation_budget.sql').exists()
record('stage-downgrade-removes-activation-file', p.returncode == 0 and ready_file and p2.returncode == 0 and not stale_file,
       {'ready_exit': p.returncode, 'ready_activation_file': ready_file,
        'pending_exit': p2.returncode, 'stale_activation_file': stale_file}, 'pending state leaves no positive-budget activation SQL')

sources = yaml.safe_load((ROOT / 'deploy/coder-candidate/platform/sources.yaml').read_text())
missing = [s for c in sources['stages']['A'] for s in c.get('paths', []) if not (ROOT / s).exists()]
record('platform-default-paths-refer-to-real-producers', not missing, {'missing': missing}, 'producer paths resolve')

# A component that promises a Deployment but contains only a Namespace must fail.
only_ns = write('namespace-only.yaml', {'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': 'synthetic-review'}})
bad_sources = write('missing-kind.sources.yaml', {'stages': {'C': [{'id': 'review-required-kind', 'owner': 'review',
                            'paths': [str(only_ns)], 'kinds': ['Deployment']}]}})
p = run('missing-kind', ['sh', 'deploy/coder-candidate/platform/render-platform.sh', '--stage', 'C',
                         '--sources', bad_sources, '--out', OUT / 'missing-kind'])
record('platform-rejects-missing-required-kind', p.returncode != 0 and not (OUT / 'missing-kind/stage-C.yaml').exists(),
       {'exit': p.returncode, 'apply_file_written': (OUT / 'missing-kind/stage-C.yaml').exists()}, 'nonzero with no apply file')

# Use actual W1/W2/W4 producer files, with ONLY a synthetic private runtime token.
# Fresh local TLS is never installed. Even these complete source paths must remain
# blocked while component image placeholders are unresolved.
run('tls', ['sh', 'deploy/lab-runtime/certs/gen.sh', OUT / 'tls'])
token = write('synthetic-runtime-token.yaml', {'apiVersion': 'v1', 'kind': 'Secret',
                'metadata': {'name': 'lab-runtime-policy-token', 'namespace': 'lab-runtime-system'},
                'stringData': {'token': 'synthetic-local-review-only'}})
fixed = copy.deepcopy(sources)
actual = {'database': 'deploy/platform/new-pilot/postgres-candidate.yaml',
          'policy': 'services/lab-policy/deploy/lab-policy.yaml',
          'idp': 'deploy/candidate-config/identity/keycloak.yaml'}
for comp in fixed['stages']['A']:
    if comp['id'] in actual:
        comp['paths'] = [actual[comp['id']]]
fixed['stages']['A'].insert(0, {'id': 'synthetic-token', 'owner': 'review', 'paths': [str(token)], 'kinds': ['Secret']})
fixed_path = write('actual-producers.sources.yaml', fixed)
p = run('actual-producers', ['sh', 'deploy/coder-candidate/platform/render-platform.sh', '--stage', 'A',
                             '--sources', fixed_path, '--out', OUT / 'actual-producers',
                             '--coder-inputs', 'deploy/coder-candidate/inputs.example.env', '--tls-dir', OUT / 'tls'])
apply = OUT / 'actual-producers/stage-A.yaml'
record('platform-rejects-unresolved-component-images', p.returncode != 0 and not apply.exists(),
       {'exit': p.returncode, 'apply_file_written': apply.exists()}, 'blocked until every image is verified and pinned')
coder_fragment = OUT / 'actual-producers/coder/coder.yaml'
if apply.exists() or coder_fragment.exists():
    all_docs = documents(apply if apply.exists() else coder_fragment)
    coder = next(d for d in all_docs if d['kind'] == 'Deployment' and d['metadata']['name'] == 'coder')
    c = coder['spec']['template']['spec']['containers'][0]
    env = {v['name']: v.get('value', v.get('valueFrom')) for v in c.get('env', [])}
    for ref in c.get('envFrom', []):
        name = ref.get('configMapRef', {}).get('name')
        for doc in all_docs:
            if doc['kind'] == 'ConfigMap' and doc['metadata']['name'] == name:
                env = {**doc.get('data', {}), **env}
    disabled = '--disable-password-auth' in c.get('args', []) or env.get('CODER_DISABLE_PASSWORD_AUTH') == 'true'
    issuer = env.get('CODER_OIDC_ISSUER_URL') or next((a.split('=', 1)[1] for a in c.get('args', []) if a.startswith('--oidc-issuer-url=')), None)
    signups_disabled = '--oidc-allow-signups=false' in c.get('args', []) or env.get('CODER_OIDC_ALLOW_SIGNUPS') == 'false'
    record('platform-consumes-oidc-only-patch', disabled and bool(issuer) and signups_disabled,
           {'password_disabled': disabled, 'oidc_issuer': issuer, 'oidc_allow_signups_explicitly_false': signups_disabled},
           'actual OIDC-only wiring, including the official OIDC_ALLOW_SIGNUPS=false setting')

# Stage C must carry the CA of the serving certificate, not empty trust roots.
admit = OUT / 'admission'
owners = [str(uuid.uuid4()), str(uuid.uuid4())]
p = run('admission', ['sh', 'deploy/lab-runtime/render-pilot.sh', '--stage', 'admission', '--out', admit,
                      '--owner-uuid', owners[0], '--owner-uuid', owners[1]])
hooks = [h for d in documents(admit / 'pilot-admission.yaml') if d['kind'] == 'ValidatingWebhookConfiguration' for h in d['webhooks']]
record('admission-bundle-contains-serving-ca', p.returncode == 0 and all(h['clientConfig'].get('caBundle') for h in hooks),
       {'exit': p.returncode, 'empty_ca_entries': sum(not h['clientConfig'].get('caBundle') for h in hooks)}, 'matching CA in all three entries')


class SyntheticAPI(BaseHTTPRequestHandler):
    archive = None
    role = 'coder'
    version = str(uuid.uuid4())
    template = str(uuid.uuid4())
    job = str(uuid.uuid4())
    def log_message(self, *_):
        pass
    def do_GET(self):
        if '/provisionerjobs/' in self.path:
            body = {'status': 'succeeded'}
        elif '/api/v2/templateversions/' in self.path:
            body = {'id': self.version, 'template_id': self.template}
        elif '/api/v2/templates/' in self.path:
            body = {'id': self.template, 'description': '', 'active_version_id': self.version}
        else:
            body = {'synthetic': True, 'upstream': self.role}
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(body).encode())
    def do_POST(self):
        data = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        if self.path == '/api/v2/files':
            type(self).archive = data; body = {'hash': 'synthetic-review-file'}
        elif self.path.endswith('/templateversions'):
            body = {'id': self.version, 'job': {'id': self.job}}
        else:
            body = {'id': self.template}
        self.send_response(201); self.end_headers(); self.wfile.write(json.dumps(body).encode())
    def do_PATCH(self):
        self.rfile.read(int(self.headers.get('Content-Length', 0)))
        self.send_response(403); self.end_headers(); self.wfile.write(b'{}')


api = ThreadingHTTPServer(('127.0.0.1', 0), SyntheticAPI)
thread = threading.Thread(target=api.serve_forever, daemon=True); thread.start()
route_servers = []
try:
    cfg = yaml.safe_load((ROOT / 'deploy/candidate-config/cluster-candidate.example.yaml').read_text())
    cfg['templates'] = {str(uuid.uuid4()): {'name': 'synthetic-review-cpu', 'pool': 'cpu', 'publish': True,
                          'allowed_member_roles': ['member'], 'editable_by_members': False}}
    cfg_file = write('publish.yaml', cfg)
    p = run('publish', [sys.executable, 'deploy/candidate-config/identity/publish_template.py', cfg_file,
                        '--coder-url', f'http://127.0.0.1:{api.server_port}', '--org-id', str(uuid.uuid4()),
                        '--template-dir', ROOT / 'deploy/coder-pilot/workspace', '--outdir', OUT / 'publisher', '--apply'],
            env=dict(os.environ, CODER_ADMIN_TOKEN='synthetic-review-token-only',
                     CODER_MEMBER_TOKEN='synthetic-member-review-token-only',
                     NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost'))
    tf = ''
    if SyntheticAPI.archive:
        with tarfile.open(fileobj=io.BytesIO(SyntheticAPI.archive)) as archive:
            tf = archive.extractfile('main.tf').read().decode()
    calls_helper = 'data "external"' in tf and 'lab-policy-helper' in tf
    record('publisher-archives-approved-workspace-template', calls_helper and 'kubernetes_' in tf,
           {'exit': p.returncode, 'archive_tf_lines': len(tf.splitlines()), 'calls_policy_helper': calls_helper,
            'has_kubernetes_resources': 'kubernetes_' in tf}, 'actual trusted workspace TF, including helper and Kubernetes resources')
    record('publisher-valid-api-protocol-completes', p.returncode == 0 and (OUT / 'publisher/template-result.json').exists(),
           {'exit': p.returncode, 'result_exists': (OUT / 'publisher/template-result.json').exists(),
            'type_error': 'TypeError' in p.stderr}, 'upload/import/poll/readback/member-denial all complete')

    # Real Caddy binary, temporary loopback-only config. No system service/config touched.
    caddy = Path('/home/jay1an/coder/snapshot-2026-11-13/server/coder-notebooks-edge.DnHrznwN/caddy')
    if not caddy.exists():
        raise RuntimeError('Caddy executable is needed for independent route checks')
    route = (ROOT / 'deploy/coder-candidate/network/caddy-routes.caddyfile').read_text()
    idp_block = route.split('idp-candidate.lab.internal {', 1)[1]
    coder_block = route.split('coder-candidate.lab.internal {', 1)[1].split('*.apps.coder-candidate.lab.internal', 1)[0].strip()
    # Remove only the trailing first block separator/comments, preserving route contents.
    coder_block = coder_block[:coder_block.rfind('}') + 1]
    def port():
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0)); return s.getsockname()[1]
    p_idp, p_coder = port(), port()
    text = '{\n admin off\n auto_https off\n}\n' + f'http://127.0.0.1:{p_idp} {{' + idp_block
    text += f'\nhttp://127.0.0.1:{p_coder} {{\n' + coder_block + '\n'
    text = text.replace('10.0.0.179:30083', f'127.0.0.1:{api.server_port}').replace('10.0.0.179:30080', f'127.0.0.1:{api.server_port}')
    for nodeport, role in [(30081, 'portal'), (30082, 'policy')]:
        handler = type('Route' + role, (SyntheticAPI,), {'role': role})
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True); worker.start()
        route_servers.append((server, worker))
        text = text.replace(f'10.0.0.179:{nodeport}', f'127.0.0.1:{server.server_port}')
    config = OUT / 'local-routes.Caddyfile'; config.write_text(text)
    with (OUT / 'caddy.log').open('wb') as log:
        child = subprocess.Popen([str(caddy), 'run', '--config', str(config), '--adapter', 'caddyfile'],
                                 cwd=OUT, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                                 env=dict(os.environ, NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost'))
    try:
        for _ in range(50):
            if child.poll() is not None:
                raise RuntimeError('Local Caddy stopped; see private log')
            with socket.socket() as s:
                if s.connect_ex(('127.0.0.1', p_idp)) == 0:
                    break
            time.sleep(.1)
        def get(port, path):
            try:
                with LOCAL_HTTP.open(f'http://127.0.0.1:{port}' + path, timeout=5) as response:
                    return response.status, response.read().decode()
            except HTTPError as exc:
                return exc.code, exc.read().decode()
        for name, path, expected in [
            ('idp-route-oidc-positive', '/realms/lab-candidate/protocol/openid-connect/auth', 200),
            ('idp-route-discovery', '/realms/lab-candidate/.well-known/openid-configuration', 200),
            ('idp-route-admin-denied', '/admin/master/console', 403),
            ('idp-route-other-realm-denied', '/realms/master/protocol/openid-connect/auth', 403),
        ]:
            status, _ = get(p_idp, path)
            record(name, status == expected, {'status': status}, expected)
        for path, upstream in [('/lab/', 'portal'), ('/api/v2/lab/platform/me', 'policy')]:
            status, body = get(p_coder, path)
            actual = json.loads(body).get('upstream') if status == 200 else None
            record('same-origin-route-' + upstream, actual == upstream, {'upstream': actual}, upstream)
    finally:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill(); child.wait()
finally:
    for server, worker in route_servers:
        server.shutdown(); server.server_close(); worker.join()
    api.shutdown(); api.server_close(); thread.join()

summary = {'passed': sum(r['passed'] for r in ROWS), 'failed': sum(not r['passed'] for r in ROWS),
           'real_cluster_write': False, 'synthetic_http_only': True, 'rows': ROWS}
(OUT / 'review.json').write_text(json.dumps(summary, indent=2))
print(json.dumps({'out': str(OUT), 'passed': summary['passed'], 'failed': summary['failed']}))
sys.exit(1 if summary['failed'] else 0)

#!/usr/bin/env python3
"""Review R8P executable branches with owned synthetic HTTP/TLS files only."""
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import uuid
import yaml

ROOT = Path(__file__).resolve().parents[2]
os.umask(0o077)
os.environ['NO_PROXY'] = os.environ['no_proxy'] = '127.0.0.1,localhost'
OUT = ROOT / 'target/review-round8p' / ('execution-' + uuid.uuid4().hex[:8])
OUT.mkdir(parents=True, mode=0o700)
ROWS = []


def run(name, argv, **kw):
    p = subprocess.run([str(a) for a in argv], cwd=ROOT, capture_output=True, text=True, timeout=40, **kw)
    (OUT / (name + '.stdout')).write_text(p.stdout)
    (OUT / (name + '.stderr')).write_text(p.stderr)
    return p


def record(name, passed, actual, expected):
    row = dict(name=name, passed=bool(passed), actual=actual, expected=expected)
    ROWS.append(row); print(json.dumps(row), flush=True)


def read_docs(path):
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def write_docs(path, docs):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump_all(docs, sort_keys=False))
    return path


def module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    result = importlib.util.module_from_spec(spec); spec.loader.exec_module(result)
    return result


bootstrap = module('review_bootstrap', 'deploy/candidate-config/identity/bootstrap_identities.py')
publisher = module('review_publisher', 'deploy/candidate-config/identity/publish_template.py')
exporter = module('review_exporter', 'deploy/candidate-config/identity/export_manifests.py')
record('w2-default-source-root-is-current-checkout', publisher.ROOT == ROOT and exporter.ROOT == ROOT,
       {'publisher': str(publisher.ROOT), 'exporter': str(exporter.ROOT), 'reviewed_checkout': str(ROOT)},
       'artifacts come from the checkout whose commit is being reviewed')


@contextlib.contextmanager
def server(handler):
    instance = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    worker = threading.Thread(target=instance.serve_forever, daemon=True); worker.start()
    try:
        yield instance, 'http://127.0.0.1:' + str(instance.server_port)
    finally:
        instance.shutdown(); instance.server_close(); worker.join()


class Quiet(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass
    def reply(self, status, body):
        self.send_response(status); self.end_headers(); self.wfile.write(json.dumps(body).encode())


# A redirect to another local port is outside the supplied trusted API origin.
# The only token used is random synthetic data created for this invocation.
class Sink(Quiet):
    received_token = False
    requests = 0
    def do_GET(self):
        type(self).requests += 1
        type(self).received_token |= bool(self.headers.get('Authorization') or self.headers.get('Coder-Session-Token'))
        self.reply(200, {})


with server(Sink) as (sink, sink_url):
    class Redirect(Quiet):
        requests = 0
        def do_GET(self):
            type(self).requests += 1
            self.send_response(302); self.send_header('Location', sink_url + '/outside-approved-origin'); self.end_headers()
    with server(Redirect) as (_, base):
        for name, helper in [('bootstrap', bootstrap), ('publisher', publisher)]:
            Sink.received_token = False; Sink.requests = 0; Redirect.requests = 0
            refused = False
            try:
                if name == 'bootstrap' and not hasattr(helper, 'call'):
                    # Bootstrap now calls this shared production client directly.
                    client = helper.httpclient.Client(); client.allow(base)
                    client.request('GET', base + '/approved-origin', token=secrets.token_urlsafe(24), scheme='bearer')
                else:
                    if hasattr(helper, 'CLIENT') and helper.CLIENT is None:
                        helper.CLIENT = __import__('httpclient').Client(); helper.CLIENT.allow(base)
                    helper.call(base, 'GET', '/approved-origin', token=secrets.token_urlsafe(24))
            except Exception as exc:
                refused = type(exc).__name__ == 'Refused'
            record(name + '-refuses-token-redirect-to-unregistered-origin', Sink.requests == 0 and Redirect.requests == 1 and refused,
                   {'approved_requests': Redirect.requests, 'explicit_refusal': refused,
                    'unregistered_requests': Sink.requests, 'synthetic_token_received': Sink.received_token},
                   'destination is rejected before any request/token leaves the supplied API origin')


cfg = yaml.safe_load((ROOT / 'deploy/candidate-config/cluster-candidate.example.yaml').read_text())
config = OUT / 'candidate.yaml'; config.write_text(yaml.safe_dump(cfg, sort_keys=False))
token = secrets.token_urlsafe(24)
env = dict(os.environ, IDP_ADMIN_TOKEN=token, CODER_ADMIN_TOKEN=token)
for identity in cfg['identities']:
    env['LAB_IDP_' + identity['alias'].upper() + '_PASSWORD'] = ''.join(secrets.choice('0123456789') for _ in range(5))


class BootstrapAPI(Quiet):
    reject_client = False
    coder_creations = 0
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))))
        if self.path.endswith('/clients') and self.reject_client:
            self.reply(409, {'error': 'synthetic existing client with a different configuration'}); return
        if self.path == '/api/v2/users':
            type(self).coder_creations += 1
            self.reply(201, {'id': str(uuid.uuid4()), 'login_type': body['login_type']}); return
        self.reply(201, {})


with server(BootstrapAPI) as (_, base):
    def bootstrap_cmd(folder):
        return [sys.executable, 'deploy/candidate-config/identity/bootstrap_identities.py', config,
                '--coder-url', base, '--idp-url', base, '--org-id', str(uuid.uuid4()),
                '--secret-out', OUT / folder / 'client-secret', '--apply']
    p = run('bootstrap-fresh', bootstrap_cmd('fresh'), env=env)
    record('bootstrap-fresh-protocol-positive', p.returncode == 0 and BootstrapAPI.coder_creations == 2,
           {'exit': p.returncode, 'coder_creations': BootstrapAPI.coder_creations}, 'two synthetic OIDC Coder users created')
    BootstrapAPI.reject_client = True; BootstrapAPI.coder_creations = 0
    p = run('bootstrap-conflict', bootstrap_cmd('conflict'), env=env)
    record('bootstrap-stops-on-unverified-existing-client', p.returncode != 0 and BootstrapAPI.coder_creations == 0,
           {'exit': p.returncode, 'coder_creations_after_client_409': BootstrapAPI.coder_creations},
           'existing client/secret/redirects are verified or initialization stops before creating users')

# Actual TLS chain/key mismatch, not a nonempty-string test.
for name in ('tls-a', 'tls-b'):
    p = run(name, ['sh', 'deploy/lab-runtime/certs/gen.sh', OUT / name])
    if p.returncode:
        raise RuntimeError('Could not create local synthetic serving certificates')
owners = [str(uuid.uuid4()), str(uuid.uuid4())]


def admission(name, tls, output):
    return run(name, ['sh', 'deploy/lab-runtime/render-pilot.sh', '--stage', 'admission', '--tls-dir', tls,
                       '--out', output, '--owner-uuid', owners[0], '--owner-uuid', owners[1]])


good_out = OUT / 'admission-good'
p = admission('tls-positive', OUT / 'tls-a', good_out)
record('admission-certificate-chain-positive', p.returncode == 0 and (good_out / 'pilot-admission.yaml').exists(),
       {'exit': p.returncode}, 'matching local TLS chain renders')
for name, replacement in [('wrong-ca', 'ca.crt'), ('wrong-key', 'tls.key')]:
    tls = OUT / name; shutil.copytree(OUT / 'tls-a', tls)
    shutil.copyfile(OUT / 'tls-b' / replacement, tls / replacement)
    target = OUT / ('admission-' + name)
    p = admission(name, tls, target)
    record('admission-rejects-' + name, p.returncode != 0 and not (target / 'pilot-admission.yaml').exists(),
           {'exit': p.returncode, 'apply_file_written': (target / 'pilot-admission.yaml').exists()},
           'mismatched serving CA/private key is rejected with no apply file')
p = admission('stale-after-missing-tls', OUT / 'nonexistent-tls', good_out)
record('admission-refusal-removes-prior-apply-file', p.returncode != 0 and not (good_out / 'pilot-admission.yaml').exists(),
       {'exit': p.returncode, 'stale_apply_file': (good_out / 'pilot-admission.yaml').exists()}, 'TLS failure leaves no old apply file')

# Resolving only image syntax cannot make missing namespaces/Secrets deployable.
# These are actual producer manifests with explicitly synthetic image substitutions.
sources = yaml.safe_load((ROOT / 'deploy/coder-candidate/platform/sources.yaml').read_text())
p = run('runtime-base', ['sh', 'deploy/lab-runtime/render-pilot.sh', '--stage', 'base', '--out', OUT / 'runtime-base'])
for component in sources['stages']['A']:
    ident = component['id']
    if ident == 'runtime-base':
        docs = read_docs(OUT / 'runtime-base/pilot-base.yaml')
    elif 'paths' in component:
        docs = []
        for item in component['paths']:
            path = ROOT / item
            if path.is_dir():
                result = run('kustomize-' + ident, ['kubectl', 'kustomize', path])
                docs.extend(d for d in yaml.safe_load_all(result.stdout) if d)
            else:
                docs.extend(read_docs(path))
    else:
        continue
    if ident == 'policy' and not any(d['kind'] == 'ServiceAccount' for d in docs):
        # Satisfy this separate declared-kind blocker to isolate missing Secrets.
        docs.append({'apiVersion': 'v1', 'kind': 'ServiceAccount',
                     'metadata': {'name': 'synthetic-review-sa', 'namespace': 'lab-policy'}})
    for doc in docs:
        if doc.get('kind') in ('Deployment', 'StatefulSet', 'DaemonSet', 'Job', 'ReplicaSet'):
            pod = doc['spec']['template']['spec']
            for container in pod.get('containers', []) + pod.get('initContainers', []):
                container['image'] = 'synthetic-review.invalid/' + ident + '@sha256:' + 'ab' * 32
    rendered = write_docs(OUT / 'producer-fixtures' / (ident + '.yaml'), docs)
    component.pop('generated', None); component['paths'] = [str(rendered)]
runtime_token = write_docs(OUT / 'synthetic-runtime-token.yaml', [{'apiVersion': 'v1', 'kind': 'Secret',
                         'metadata': {'name': 'lab-runtime-policy-token', 'namespace': 'lab-runtime-system'},
                         'stringData': {'token': secrets.token_urlsafe(24)}}])
sources['stages']['A'].insert(0, {'id': 'runtime-token', 'owner': 'review', 'paths': [str(runtime_token)], 'kinds': ['Secret']})
manifest = OUT / 'synthetic-images.sources.yaml'; manifest.write_text(yaml.safe_dump(sources, sort_keys=False))
target = OUT / 'missing-private-inputs'
p = run('missing-private-inputs', ['sh', 'deploy/coder-candidate/platform/render-platform.sh', '--stage', 'A',
                                  '--sources', manifest, '--out', target, '--coder-inputs',
                                  'deploy/coder-candidate/inputs.example.env', '--tls-dir', OUT / 'tls-a'])
record('platform-still-blocks-missing-namespaces-and-credential-secrets', p.returncode != 0 and not (target / 'stage-A.yaml').exists(),
       {'exit': p.returncode, 'apply_file_written': (target / 'stage-A.yaml').exists()},
       'synthetic image strings do not satisfy missing namespace/credential/provenance inputs')

# Parse final env with the pinned official binary; --write-config short-circuits
# startup before any database/server/identity initialization.
p = run('coder-fragment', ['sh', 'deploy/coder-candidate/render.sh', '--inputs',
                           'deploy/coder-candidate/inputs.example.env', '--out', OUT / 'coder.yaml'])
coder_docs = read_docs(OUT / 'coder.yaml')
config_map = next(d for d in coder_docs if d['kind'] == 'ConfigMap' and d['metadata']['name'] == 'coder-env')
clean_env = {k: v for k, v in os.environ.items() if not k.startswith(('CODER_', 'LAB_POLICY_'))}
clean_env.update({k: v for k, v in config_map['data'].items() if k.startswith('CODER_')})
clean_env['CODER_CACHE_DIRECTORY'] = str(OUT / 'coder-cache')
binary = '/home/jay1an/coder/snapshot-2026-11-13/server/coder-2.38.7/binaries/coder'
p = run('official-coder-config', [binary, '--global-config', OUT / 'coder-config', 'server', '--write-config'], env=clean_env)
parsed = yaml.safe_load(p.stdout) if p.returncode == 0 else {}
oidc = parsed.get('oidc', {})
record('official-coder-parses-signups-disabled-and-three-scopes',
       p.returncode == 0 and oidc.get('allowSignups') is False and oidc.get('scopes') == ['openid', 'profile', 'email'],
       {'exit': p.returncode, 'allow_signups': oidc.get('allowSignups'), 'scopes': oidc.get('scopes')},
       'official binary parses allowSignups=false and exactly openid/profile/email')

summary = dict(passed=sum(r['passed'] for r in ROWS), failed=sum(not r['passed'] for r in ROWS),
               rows=ROWS, synthetic_http_tls_only=True, cluster_write=False)
(OUT / 'review.json').write_text(json.dumps(summary, indent=2))
print(json.dumps({'out': str(OUT), 'passed': summary['passed'], 'failed': summary['failed']}))
sys.exit(1 if summary['failed'] else 0)

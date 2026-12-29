"""Run the current Policy and Resources binaries on loopback for one check."""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass, field
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import sources
from .isolated import ROOT, environment, postgres
from .scratch import temporary

PORTAL = ROOT / 'web/lab-portal'
CLIENT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
# Deployment supplies the pool names separately. Counts match the fixture node.
POOLS = """
INSERT INTO resource_pools
    (id,display_name,open,closed_reason,gpu_model,gpu_count_total,gpu_count_allocated,
     max_lease_seconds,requires_approval_for)
VALUES
    ('cpu','CPU',true,'','none',NULL,NULL,259200,'{}'),
    ('gpu-standard','标准 GPU',true,'','Tesla-T4',2,1,86400,'{basic}'),
    ('gpu-premium','高性能 GPU',false,'试点未配置高性能显卡','none',0,0,43200,'{basic,gpu}')
ON CONFLICT (id) DO NOTHING
"""


@dataclass(frozen=True)
class Stack:
    api: str
    resources: str
    coder_url: str
    app_hostname: str
    output: Path
    processes: tuple[subprocess.Popen, ...]
    database: dict = field(repr=False)
    internal_api: str
    runtime_token: str = field(repr=False)

    @property
    def base(self):
        return self.api + '/api/v2/lab/platform'


def get(url, profile=None, *, internal=False):
    headers = {}
    if profile:
        if internal:
            headers['Authorization'] = 'Bearer ' + profile
        else:
            headers['Cookie'] = 'coder_session_token=' + profile
    try:
        response = CLIENT.open(urllib.request.Request(url, headers=headers), timeout=5)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        raw = response.read()
        try:
            return response.status, json.loads(raw)
        except json.JSONDecodeError:
            return response.status, {'plain_text': raw.decode()}


@contextmanager
def source(handler):
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            thread.join(timeout=2)


def endpoints():
    # Reserve distinct ephemeral ports during selection, not during the build.
    with ExitStack() as resources:
        for _ in range(3):
            sock = resources.enter_context(socket.socket())
            sock.bind(('127.0.0.1', 0))
            yield '127.0.0.1:' + str(sock.getsockname()[1])


@contextmanager
def service(name, command, env, url, output):
    log = output / (name + '.log')
    with log.open('w') as stream:
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
        try:
            for _ in range(150):
                if process.poll() is not None:
                    break
                try:
                    ready = get(url + '/healthz')[0] == 200
                except OSError:
                    ready = False
                if ready:
                    yield process
                    return
                time.sleep(0.1)
            raise RuntimeError(f'{name} did not become ready. See {log}')
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def build(folder):
    for name, pkg in [('lab-resources', '.'), ('lab-policy', './cmd/lab-policy')]:
        subprocess.run(['go', 'build', '-o', folder / name, pkg], cwd=ROOT / 'services' / name,
                       env=dict(environment(), TMPDIR=str(folder)), check=True, timeout=180)


@contextmanager
def running(output, preview_port=None):
    sources.STATE.update(telemetry=True, cpu='125000000n', workspace='running')
    with ExitStack() as stack:
        folder = Path(stack.enter_context(temporary('lab-services-')))
        build(folder)
        pg = stack.enter_context(postgres())
        kube = stack.enter_context(source(sources.Kube))
        coder = stack.enter_context(source(sources.Coder))
        resources, public, internal = endpoints()
        resource_url, api = 'http://' + resources, 'http://' + public
        token_file = folder / 'synthetic-sa-token'
        token_file.write_text('synthetic-kube-read-token')
        env = dict(environment(), LAB_RESOURCES_LISTEN=resources,
                   LAB_RESOURCES_READ_TOKEN=sources.READ_TOKEN, KUBERNETES_API=kube,
                   KUBERNETES_TOKEN_FILE=str(token_file), KUBERNETES_CA_FILE='/etc/ssl/certs/ca-certificates.crt',
                   LAB_RESOURCES_STANDARD_MODELS='Tesla T4',
                   LAB_RESOURCES_PERMISSION_LABELS=json.dumps({'compute-review-01': '标准'}))
        reader = stack.enter_context(service('lab-resources', [folder / 'lab-resources'], env, resource_url, output))
        coder_url = 'https://coder.review.invalid' if preview_port else sources.ACCESS_URL
        hostname = '*.apps.review.invalid' if preview_port else sources.APP_HOSTNAME
        origins = [api] + ([f'http://127.0.0.1:{preview_port}'] if preview_port else [])
        runtime_token = secrets.token_hex(32)
        env = dict(environment(), LAB_POLICY_DATABASE_URL=pg['LAB_POLICY_TEST_DSN'],
                   LAB_POLICY_PUBLIC_LISTEN=public, LAB_POLICY_INTERNAL_LISTEN=internal,
                   LAB_POLICY_CODER_URL=coder, LAB_POLICY_CODER_TOKEN=sources.SESSION,
                   LAB_POLICY_CODER_ACCESS_URL=coder_url, LAB_POLICY_CODER_APP_HOSTNAME=hostname,
                   LAB_POLICY_RESOURCES_URL=resource_url, LAB_POLICY_RESOURCES_TOKEN=sources.READ_TOKEN,
                   LAB_POLICY_CSRF_KEY=secrets.token_hex(32),
                   LAB_POLICY_TRAINING_OWNERS=sources.TRAINER, LAB_POLICY_TRAINING_HARDWARE='true',
                   LAB_PUBLIC_VOLUME_CLAIMS=json.dumps({sources.TRAINER: ['datasets']}),
                   LAB_POLICY_SERVICE_TOKENS='runtime:' + runtime_token,
                   LAB_POLICY_STUDENT_ENROLLMENT='true' if preview_port else 'false',
                   LAB_POLICY_BOOTSTRAP_ADMIN=sources.OTHER, LAB_POLICY_ALLOWED_ORIGINS=','.join(origins))
        policy = stack.enter_context(service('lab-policy', [folder / 'lab-policy'], env, api, output))
        subprocess.run(['psql', '-X', pg['LAB_POLICY_TEST_DSN'], '-v', 'ON_ERROR_STOP=1', '-c', POOLS],
                       env=pg, check=True, timeout=10, stdout=subprocess.DEVNULL)
        yield Stack(api, resource_url, coder_url, hostname, output, (reader, policy), pg,
                    'http://' + internal, runtime_token)

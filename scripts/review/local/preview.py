"""Optional loopback preview with synthetic identities and no live cloud links."""
import json
import os
from pathlib import Path
import signal
import subprocess
import time

from . import sources
from .browser_env import browser_environment
from .isolated import ROOT, environment
from .training import finish_training, start_training, training_runtime
from .services import PORTAL, service


def run_browser(stack, origin, env):
    """Respond as Runtime to the one training job submitted in Chromium.

    Nothing is deployed. Runtime credentials stay in the parent process, and
    neither the proxy nor the student's page gets a privileged test endpoint.
    """
    command = ['node', Path(__file__).with_name('enrollment.cjs'), origin, stack.output]
    deadline = time.monotonic() + 120
    job_id = None
    with subprocess.Popen(command, env=env, cwd=ROOT) as browser:
        try:
            while browser.poll() is None and time.monotonic() < deadline:
                plans = training_runtime(stack, 'poll')['items']
                if plans:
                    (preparing,) = plans
                    job_id = preparing['id']
                    start_training(stack, preparing)
                    break
                try:
                    browser.wait(timeout=0.4)
                except subprocess.TimeoutExpired:
                    pass
            result = browser.wait(timeout=max(0, deadline - time.monotonic()))
            if result:
                raise subprocess.CalledProcessError(result, command)
        finally:
            if browser.poll() is None:
                browser.terminate()
    assert job_id, 'browser did not submit a training job'
    finish_training(stack, job_id)


def serve(stack, port, *, browser=False):
    dist = stack.output / 'portal-dist'
    build_env = dict(environment(), VITE_PORTAL_ENV='review', VITE_REVIEW_PREVIEW='true',
                     VITE_CODER_ACCESS_URL=stack.coder_url, VITE_CODER_APP_HOSTNAME=stack.app_hostname,
                     VITE_ALLOW_FIXTURE='false', VITE_CLOUD_DRIVE_ENABLED='disabled',
                     VITE_IDP_RUNTIME_CONFIG='false')
    with (stack.output / 'portal-build.log').open('w') as log:
        subprocess.run(['node_modules/.bin/vite', 'build', '--outDir', dist], cwd=PORTAL,
                       env=build_env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=120)
    env = dict(environment(), MEMBER_SESSION_TOKEN=sources.SESSION, ADMIN_SESSION_TOKEN=sources.ADMIN_SESSION,
               ADVANCED_SESSION_TOKEN=sources.ADVANCED_SESSION, TRAINER_SESSION_TOKEN=sources.TRAINER_SESSION)
    command = ['node', PORTAL / 'integration/portal-proxy.mjs', '--port', str(port),
               '--dist', dist, '--api', stack.api]
    origin = f'http://127.0.0.1:{port}'
    with service('portal-proxy', command, env, origin, stack.output) as proxy:
        if browser:
            with browser_environment(environment()) as browser_env:
                run_browser(stack, origin, browser_env)
            return
        address = origin + '/lab/?token=member'
        metadata = {'pid': os.getpid(), 'portal': address, 'api': stack.base,
                    'upstreams': 'Synthetic Kubernetes and Coder, real Lab services and temporary PostgreSQL'}
        (stack.output / 'review-stack.json').write_text(json.dumps(metadata, indent=2) + '\n')
        print('REVIEW_PORTAL_READY', address, flush=True)
        while True:
            if any(process.poll() is not None for process in (*stack.processes, proxy)):
                raise RuntimeError('a local service exited')
            time.sleep(1)


def stop(signum, frame):
    raise KeyboardInterrupt


def handle_sigterm():
    signal.signal(signal.SIGTERM, stop)

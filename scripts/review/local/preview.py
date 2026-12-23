"""Optional loopback preview with synthetic identities and no live cloud links."""
import json
import os
from pathlib import Path
import signal
import subprocess
import time

from . import sources
from .isolated import ROOT, environment
from .services import PORTAL, service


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
               ADVANCED_SESSION_TOKEN=sources.ADVANCED_SESSION)
    command = ['node', PORTAL / 'integration/portal-proxy.mjs', '--port', str(port),
               '--dist', dist, '--api', stack.api]
    origin = f'http://127.0.0.1:{port}'
    with service('portal-proxy', command, env, origin, stack.output) as proxy:
        if browser:
            browser_env = environment()
            if os.environ.get('LAB_BROWSER_DEPS'):
                browser_env['LAB_BROWSER_DEPS'] = str(Path(os.environ['LAB_BROWSER_DEPS']).resolve())
            subprocess.run(['node', Path(__file__).with_name('enrollment.cjs'), origin, stack.output],
                           env=browser_env, check=True, cwd=ROOT, timeout=120)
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

"""Stream verified QA manifests into the temporary owner's CPU workspace."""

import json
from pathlib import Path
import subprocess

from qa_dav import QA, require


def checked_pod(trial, client):
    # Keep the Coder identity, pinned CPU template and exact live build
    # checks, even though file retirement needs a non-interactive stream.
    agent = trial.g
    build = agent.ws(client)
    require(agent.owner == QA and agent.state['env'] == 'cpu'
            and build['status'] == 'running' and build['id'] == agent.state['build']
            and build['template_version_id'] == agent.version, 'unexpected QA build')
    pod, = agent.pods()
    meta = pod['metadata']
    labels = meta['labels']
    require(meta['namespace'] == 'coder-u-' + QA and not meta.get('deletionTimestamp')
            and labels['app'] == 'coder-workspace' and labels['lab.example/owner-id'] == QA
            and labels['lab.example/managed-by'] == 'lab-runtime'
            and labels['lab.example/workspace-id'] == agent.state['wid']
            and pod['status']['phase'] == 'Running', 'unexpected QA workspace')
    dev, = [c for c in pod['spec']['containers'] if c['name'] == 'dev']
    require(dev['image'] == trial.mod.svc.pin.catalog.refs[trial.choices['cpu']]
            and dev['resources']['limits'].get('nvidia.com/gpu', '0') == '0',
            'unexpected QA container')
    return meta['name']


def owner_sweep(web, client, trees, again):
    # Send only JSON over stdin. Never put a manifest into an interactive
    # command URL or depend on a terminal staying open after the last byte.
    pod = checked_pod(web.trials(), client)
    source = Path(__file__).with_name('owner_cleanup.py').read_text()
    program = source + """
import json, sys
os.chdir(Path.home())
request = json.load(sys.stdin)
remove_exact(request['trees'], resume=request['again'])
print('verified QA retirement')
"""
    result = subprocess.run(
        ['kubectl', '--context', web.CONTEXT, '-n', 'coder-u-' + QA, 'exec', '-i', pod, '-c', 'dev',
         '--', 'python', '-IBu', '-c', program],
        input=json.dumps(dict(trees=trees, again=again)), text=True, capture_output=True, timeout=150,
    )
    require(result.returncode == 0 and result.stdout.strip() == 'verified QA retirement',
            'owner manifest retirement unconfirmed, inspect only the selected QA paths')


def remove_verified(trees, *, again=False):
    """Let the ordinary workspace retirement checks finish even on a mismatch."""
    from r76 import workspace

    errors = []

    def sweep(client, env):
        try:
            require(env == 'cpu', 'expected temporary QA CPU workspace')
            owner_sweep(workspace.web, client, trees, again)
            print('PASS exact test manifests checked and removed by owner')
        except (Exception, SystemExit) as exc:
            errors.append(exc)

    workspace.trial(sweep)
    if errors:
        raise errors[0]

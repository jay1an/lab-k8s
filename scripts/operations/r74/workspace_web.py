"""Check the current network grants or exercise web access on only the lab QA workspace."""
import argparse
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'scripts/operations/r71'), str(ROOT / 'scripts/operations')]
import workspaces as workspace
from r71.cluster_checks import read
from release_bundle import k, require
from r71.rollout_tools import services, trials
from r71.versions import TEMPLATES

QA = '5453e237-fd55-41db-9610-4eb255ae3283'
NS = 'coder-u-' + QA
CONTEXT = 'kubernetes-admin@lab-gpu-cloud'
RULE = 'lab-runtime-public-web'
FOLDER = ROOT / 'target/r74/web'
BLOCKS = json.loads((ROOT / 'services/lab-runtime/internal/project/web_exceptions.json').read_text())


def spec(owner, enabled):
    selector = {
        'matchLabels': {'app': 'coder-workspace', 'lab.example/managed-by': 'lab-runtime',
                        'lab.example/owner-id': owner},
        'matchExpressions': [{'key': 'lab.example/workspace-id', 'operator': 'Exists'}],
    }
    result = {'policyTypes': ['Egress'], 'podSelector': selector}
    if enabled:
        result['egress'] = [{'to': [{'ipBlock': {'cidr': '0.0.0.0/0', 'except': BLOCKS}}],
                             'ports': [{'protocol': 'TCP', 'port': port} for port in (80, 443)]}]
    return result


def check_ranges():
    ranges = [ipaddress.IPv4Network(item) for item in BLOCKS]
    for block in ['10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10', '169.254.0.0/16',
                  '127.0.0.0/8', '47.108.198.164/32', '224.0.0.0/4', '240.0.0.0/4']:
        require(any(ipaddress.IPv4Network(block).subnet_of(b) for b in ranges), 'missing exclusion ' + block)
    nodes = read('nodes')['items']
    for node in nodes:
        for cidr in node['spec']['podCIDRs']:
            require(any(ipaddress.ip_network(cidr).subnet_of(b) for b in ranges), 'Pod address not excluded')
        for addr in node['status']['addresses']:
            if addr['type'] in ('InternalIP', 'ExternalIP'):
                require(any(ipaddress.ip_address(addr['address']) in b for b in ranges), 'node address not excluded')
    for service in read('services', '-A')['items']:
        for addr in service['spec'].get('clusterIPs', []):
            if addr != 'None':
                require(any(ipaddress.ip_address(addr) in b for b in ranges), 'Service address not excluded')


def inspect(mode):
    check_ranges()
    policies = {(p['metadata']['namespace'], p['metadata']['name']): p['spec']
                for p in read('netpol', '-A')['items']}
    active = set()
    disabled = 0
    for item in read('ns', '-l', 'lab.example/managed-by=lab-runtime')['items']:
        meta = item['metadata']
        ns, labels = meta['name'], meta['labels']
        if not ns.startswith('coder-u-'):
            continue
        owner = labels['lab.example/owner-id']
        require(ns == 'coder-u-' + owner and not meta.get('deletionTimestamp'), 'unexpected owner namespace')
        deny = policies[ns, 'lab-runtime-default-deny']
        require(deny == {'podSelector': {}, 'policyTypes': ['Ingress', 'Egress']}, 'default isolation drift')
        require((ns, 'lab-runtime-workspace') in policies, 'missing Coder policy')
        enabled = not any(labels.get('lab.example/' + key) for key in ('suspended', 'retired'))
        if enabled:
            active.add(ns)
        else:
            disabled += 1
        current = policies.get((ns, RULE))
        if mode == 'pilot':
            require(not current or not current.get('egress'), 'already enabled')
        elif mode == 'verify' and enabled:
            require(current == spec(owner, True), 'active workspace web policy missing or changed')
        else:
            require(not current or current == spec(owner, False), 'unexpected web grant')
    require(NS in active and services().owner == QA, 'QA unavailable')
    require(not any(name.startswith('r74-web-') for ns, name in policies if ns == NS), 'unfinished QA policy')
    live = {}
    for pod in read('pods', '-A', '-l', 'app=coder-workspace')['items']:
        meta = pod['metadata']
        ns, labels = meta['namespace'], meta['labels']
        expected = spec(ns.removeprefix('coder-u-'), True)['podSelector']
        require(ns in active and labels.get('lab.example/workspace-id')
                and expected['matchLabels'].items() <= labels.items(), 'workspace selector mismatch')
        live[meta['uid']] = [x['restartCount'] for x in pod['status'].get('containerStatuses', [])]
    training = {key: val for key, val in policies.items() if key[1].startswith('lab-training')}
    print('PASS exclusions, default deny, active', len(active), 'disabled', disabled,
          'interactive Pods', len(live), 'training policies', len(training), mode)
    return live, training


def run_web(session, env):
    terminal = trials().t.terminal
    terminal(session, """
import http.client
conn = http.client.HTTPConnection('example.com', timeout=8)
conn.request('GET', '/')
assert 200 <= conn.getresponse().status < 400
conn.close()
""")
    print('PASS HTTP GET example.com')
    terminal(session, """
import urllib.request
with urllib.request.urlopen('https://pypi.org/pypi/idna/json', timeout=10) as r:
    assert r.status == 200 and json.load(r)['info']['name'] == 'idna'
""")
    print('PASS HTTPS PyPI JSON')
    terminal(session, """
import subprocess, sys, tempfile
with tempfile.TemporaryDirectory() as folder:
    subprocess.run([sys.executable,'-m','pip','--disable-pip-version-check','--no-cache-dir','install',
                    '--no-deps','--only-binary=:all:','--retries','0','--timeout','8','--target',folder,
                    'idna==3.10'], check=True, timeout=20, capture_output=True)
    assert Path(folder, 'idna', '__init__.py').is_file()
""")
    print('PASS pip install to temporary directory')
    terminal(session, """
import urllib.request
with urllib.request.urlopen('https://modelscope.cn/', timeout=10) as response:
    assert response.status == 200
""")
    print('PASS HTTPS ModelScope')
    terminal(session, """
import subprocess, tempfile
with tempfile.TemporaryDirectory() as folder:
    args = ['git','ls-remote','https://gitee.com/mirrors/git.git','HEAD']
    out = subprocess.check_output(args, cwd=folder, timeout=15,
           env=dict(PATH=os.environ['PATH'], HOME=folder, GIT_TERMINAL_PROMPT='0', GIT_CONFIG_NOSYSTEM='1'))
    assert out.strip().endswith(b'HEAD')
""")
    print('PASS Gitee HTTPS git ls-remote')


def trial(mode, env, extra_check=run_web):
    baseline = inspect(mode)
    require(workspace.active() == TEMPLATES, 'unexpected templates')
    name = 'r74-web-' + secrets.token_hex(5)
    kubectl = ['kubectl', '--context', CONTEXT, '-n', NS]
    resource = {'apiVersion': 'networking.k8s.io/v1', 'kind': 'NetworkPolicy',
                'metadata': {'namespace': NS, 'name': name}, 'spec': spec(QA, True)}
    uid = None
    version = TEMPLATES['lab-cpu-small' if env == 'cpu' else 'lab-gpu-t4']
    receipt = FOLDER / (name + '.json')
    candidate = trials().Candidate(version, version, workspace.bundle.CLI_DIGEST, receipt,
                                          'r74', exchange=True, extra_check=extra_check)
    try:
        if mode == 'pilot':
            created = json.loads(subprocess.check_output(kubectl + ['create', '-f', '-', '-o', 'json'],
                                                         input=json.dumps(resource).encode()))
            uid = created['metadata']['uid']
            require(created['spec'] == resource['spec'], 'QA grant changed')
        api = services().tpl.w
        with api.login(api.a) as session:
            session.headers['X-CSRF-Token'] = api.unquote(next(c.value for c in session.cookies if c.name == 'csrf_token'))
            trials().run(session, env, candidate=candidate)
        evidence = json.loads(receipt.read_text())
        require(evidence['verified'] and evidence['deleted'], 'workspace still present')
    finally:
        if uid:
            obj = read('netpol', name, '-n', NS)
            require(obj['metadata']['uid'] == uid and obj['spec'] == resource['spec'], 'QA policy drift')
            subprocess.run(kubectl + ['delete', 'netpol', name], check=True)
        require(inspect(mode) == baseline, 'other workspace or training policy changed during QA')


def cleanup(receipt_name):
    """Retry a stopped QA build only after confirming its exact identity."""
    require(re.fullmatch(r'r74-web-[0-9a-f]{10}\.json', receipt_name or ''), 'expected QA receipt basename')
    receipt = FOLDER / receipt_name
    require(not receipt.is_symlink() and services().owner == QA, 'QA only')
    record = json.loads(receipt.read_text())
    env = record['env']
    require(env in ('cpu', 'gpu') and re.fullmatch('r74-' + env + '-[0-9a-f]{8}', record['name']),
            'unexpected trial')
    version = TEMPLATES['lab-cpu-small' if env == 'cpu' else 'lab-gpu-t4']
    require(record['vid'] == version and not record.get('deleted'), 'receipt changed or closed')
    candidate = trials().Candidate(version, version, workspace.bundle.CLI_DIGEST, receipt, 'r74')
    api = services().tpl.w
    with api.login(api.a) as session:
        current = api.api(session, '/api/v2/workspaces/' + record['wid'])
        require(current['owner_id'] == QA and current['name'] == record['name'] and
                current['latest_build']['id'] == record['build'] and
                current['latest_build']['status'] == 'stopped', 'not this stopped trial')
        session.headers['X-CSRF-Token'] = api.unquote(next(c.value for c in session.cookies if c.name == 'csrf_token'))
        trials().run(session, env, cleanup=True, candidate=candidate)
    require(json.loads(receipt.read_text()).get('deleted'), 'trial still present')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['pilot', 'verify', 'off', 'live', 'cleanup'])
    parser.add_argument('--receipt')
    parser.add_argument('--env', choices=['cpu', 'gpu'], default='cpu')
    args = parser.parse_args()
    require(k('config', 'current-context') == CONTEXT, 'wrong cluster')
    FOLDER.mkdir(parents=True, exist_ok=True)
    with (trials().t.folder / 'trial.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        if args.action == 'cleanup':
            cleanup(args.receipt)
        elif args.action in ('pilot', 'live'):
            trial('pilot' if args.action == 'pilot' else 'verify', args.env)
        else:
            inspect(args.action)


if __name__ == '__main__':
    os.umask(0o077)
    main()

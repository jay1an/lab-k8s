"""Test public resources in a disposable QA workspace using its real terminal."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations/r74'))
import workspace_web as web

CHECKS = {
    'GitHub Git': """
subprocess.run(['git', '-c', 'http.version=HTTP/1.1', 'clone', '--depth', '1', '--',
                'https://github.com/octocat/Hello-World.git'], check=True, capture_output=True,
               timeout=30, env=dict(os.environ, GIT_TERMINAL_PROMPT='0'))
assert Path('Hello-World/README').read_text().startswith('Hello World')
""",
    'GitHub ZIP': """
import zipfile
download('https://codeload.github.com/octocat/Hello-World/zip/HEAD')
with zipfile.ZipFile('sample') as z:
    assert any(name.endswith('/README') and z.read(name).startswith(b'Hello World') for name in z.namelist())
""",
    'ModelScope': """
download('https://modelscope.cn/models/Qwen/Qwen2.5-0.5B/resolve/master/config.json')
assert json.loads(Path('sample').read_text())['model_type']=='qwen2'
""",
    'Hugging Face': """
download('https://huggingface.co/Qwen/Qwen2.5-0.5B/resolve/main/config.json')
assert json.loads(Path('sample').read_text())['model_type']=='qwen2'
"""
}
SETUP = """
import tempfile, subprocess
def download(url):
    subprocess.run(['curl','-q','--fail','--location','--proto','=https','--connect-timeout','6',
                    '--max-time','15','--max-filesize','65536','--retry','1','--continue-at','-',
                    '--output','sample',url], check=True, capture_output=True, timeout=35)
with tempfile.TemporaryDirectory() as tmp:
    os.chdir(tmp)
    exec(TEST)
"""


def run_checks(session, labels, proxy=None):
    passed = set()
    for label, code in CHECKS.items():
        if label not in labels:
            continue
        if proxy:
            code = f"os.environ.update(https_proxy={proxy!r}, HTTPS_PROXY={proxy!r}, NO_PROXY='', no_proxy='')\n" + code
        try:
            web.workspace.trial.t.terminal(session, SETUP.replace('TEST', repr(code)))
        except (RuntimeError, SystemExit):
            print('UNAVAILABLE', label)
            continue
        passed.add(label)
        print('PASS', label)
    return passed


TOOLS = {
    'modelscope': ('modelscope==1.40.3', ['--model', 'Qwen/Qwen2.5-0.5B', 'config.json',
                                          '--local_dir', 'model']),
    'hf': ('huggingface_hub==2.8.0', ['--help'])
}
TOOL_SETUP = """
import subprocess, sys
folder = Path.home() / name
env = dict(os.environ, HOME=str(folder), PIP_DISABLE_PIP_VERSION_CHECK='1', HF_HUB_DISABLE_TELEMETRY='1')
def run(args):
    seconds = 210 if 'install' in args else 72
    result = subprocess.run(args, capture_output=True, env=env, timeout=seconds, cwd=folder)
    if result.returncode:
        for message, error in [(b'No space left', 'NoSpace'), (b'SSL', 'Certificate'),
                               (b'No matching distribution', 'NoPackage'), (b'timed out', 'Timeout'),
                               (b'ModuleNotFoundError', 'Dependency')]:
            if message in result.stderr:
                raise type(error, (RuntimeError,), {})()
        result.check_returncode()
"""
TOOL_CREATE = """
folder.mkdir(mode=0o700)
run([sys.executable, '-m', 'venv', 'tool'])
"""
TOOL_INSTALL = """
run(['tool/bin/python', '-m', 'pip', 'install', '--only-binary=:all:', package])
"""
TOOL_DOWNLOAD = """
run(['tool/bin/' + binary, 'download', *args])
if binary == 'modelscope':
    assert json.loads((folder / 'model/config.json').read_text())['model_type'] == 'qwen2'
"""
TOOL_CLEAN = """
import shutil
assert name.startswith('.r75-qa-') and folder.parent == Path.home() and not folder.is_symlink()
shutil.rmtree(folder)
"""


def home_usage():
    """Collect filesystem counters only from the disposable QA CPU process."""
    g = web.workspace.trial.t.g
    pod, = g.pods()
    meta = pod['metadata']
    web.require(g.name.startswith('r74-cpu-') and meta['namespace'] == web.NS
                and meta['labels']['lab.example/owner-id'] == web.QA
                and meta['labels']['lab.example/workspace-id'] == g.state['wid']
                and meta['labels']['lab.example/build-id'] == g.state['build'], 'wrong QA build')
    claim = 'home-' + web.QA.replace('-', '')
    volume, = [v['name'] for v in pod['spec']['volumes']
               if v.get('persistentVolumeClaim', {}).get('claimName') == claim]
    dev, = [c for c in pod['spec']['containers'] if c['name'] == 'dev']
    mounts = [m['mountPath'] for m in dev['volumeMounts'] if m['name'] == volume]
    mount = min(mounts, key=len)
    code = """import os, sys, json
s = os.statvfs(sys.argv[1])
print(json.dumps([s.f_blocks*s.f_frsize, (s.f_blocks-s.f_bfree)*s.f_frsize,
                  s.f_bavail*s.f_frsize, s.f_files, s.f_files-s.f_ffree]))"""
    out = subprocess.check_output(['kubectl', '--context', web.CONTEXT, '-n', web.NS, 'exec', meta['name'],
                                   '-c', 'dev', '--', 'python3', '-IB', '-c', code, mount], timeout=15)
    size, used, free, files, allocated = json.loads(out)
    print('QA Home MiB total/used/available', size >> 20, used >> 20, free >> 20,
          'inodes total/allocated', files, allocated)
    web.require(size >= 9 << 30 and free > 0 and allocated < files, 'unexpected QA disk capacity')


def test_tools(session):
    home_usage()
    passed = set()
    for tool, (package, args) in TOOLS.items():
        name = '.r75-qa-' + secrets.token_hex(10)
        prefix = f"name, binary, package, args = {name!r}, {tool!r}, {package!r}, {args!r}\n" + TOOL_SETUP
        terminal = web.workspace.trial.t.terminal
        terminal(session, prefix + TOOL_CREATE)
        try:
            print('Installing', tool)
            terminal(session, prefix + TOOL_INSTALL, timeout=230)
            print('Checking', tool)
            terminal(session, prefix + TOOL_DOWNLOAD)
        except (SystemExit, RuntimeError):
            print('UNAVAILABLE', tool)
            continue
        finally:
            terminal(session, prefix + TOOL_CLEAN)
        print('PASS isolated workspace CLI', tool)
        passed.add(tool)
    return passed


def proxy_test(session):
    # Only the test build may reach the designated endpoint. No service, proxy
    # credentials or persistent environment variables are installed.
    g = web.workspace.trial.t.g
    pod, = g.pods()
    meta = pod['metadata']
    labels = dict(web.spec(web.QA, True)['podSelector']['matchLabels'])
    labels['lab.example/workspace-id'] = g.state['wid']
    labels['lab.example/build-id'] = g.state['build']
    web.require(g.name.startswith('r74-cpu-') and meta['namespace'] == web.NS
                and labels.items() <= meta['labels'].items(), 'expected exact QA build')
    owner = dict(apiVersion='v1', kind='Pod', uid=meta['uid'], name=meta['name'])
    name = 'r75-qa-' + meta['uid']
    spec = dict(podSelector=dict(matchLabels=labels), policyTypes=['Egress'],
                egress=[{'ports': [dict(protocol='TCP', port=7890)],
                         'to': [{'ipBlock': {'cidr': '192.168.1.20/32'}}]}])
    policy = dict(apiVersion='networking.k8s.io/v1', kind='NetworkPolicy',
                  metadata=dict(name=name, namespace=web.NS, ownerReferences=[owner]), spec=spec)
    kubectl = ['kubectl', '--context', web.CONTEXT, '-n', web.NS]
    result = json.loads(subprocess.check_output(kubectl + ['create', '-f', '-', '-o', 'json'],
                                                input=json.dumps(policy).encode()))
    try:
        web.require(result['spec'] == spec, 'unexpected policy')
        return run_checks(session, {'GitHub Git', 'GitHub ZIP', 'Hugging Face'}, 'http://192.168.1.20:7890')
    finally:
        item = web.read('networkpolicy', name, '-n', web.NS)
        web.require(item['metadata']['uid'] == result['metadata']['uid'], 'policy replaced')
        subprocess.run(kubectl + ['delete', 'networkpolicy', name, '--wait=true'], check=True)
        print('PASS temporary proxy grant removed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--proxy-trial', action='store_true', help='temporary QA-only proxy grant')
    mode.add_argument('--tools', action='store_true', help='verify isolated model download utilities')
    args = parser.parse_args()
    os.umask(0o077)
    web.require(web.svc.k('config', 'current-context') == web.CONTEXT, 'wrong cluster')
    web.FOLDER.mkdir(parents=True, exist_ok=True)
    with (web.workspace.trial.t.folder / 'trial.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        passed = set()
        def verify(session, env):
            if args.tools:
                passed.update(test_tools(session))
            else:
                passed.update(proxy_test(session) if args.proxy_trial else run_checks(session, CHECKS))
        web.trial('verify', 'cpu', extra_check=verify)
        required = {'GitHub Git', 'Hugging Face'} if args.proxy_trial else {'GitHub ZIP', 'ModelScope'}
        web.require((set(TOOLS) if args.tools else required) <= passed, 'sample download incomplete')

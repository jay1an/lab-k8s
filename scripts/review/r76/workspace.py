"""Use a temporary official QA CPU workspace. Inspect only standard mount metadata."""
import fcntl
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts/operations/r74'))
import workspace_web as web

METADATA = """
import json, os
from pathlib import Path
home = Path.home()
report = {'uid': os.getuid(), 'gid': os.getgid()}
for label, path in [('root',home), ('projects',home/'projects'), ('runs',home/'LabRuns')]:
    if path.exists():
        s = path.lstat()
        report[label] = [s.st_uid,s.st_gid,oct(s.st_mode & 0o7777),os.access(path,os.W_OK|os.X_OK)]
for line in Path('/proc/self/mountinfo').read_text().splitlines():
    fields=line.split()
    if fields[4]==str(home):
        index=fields.index('-')
        report['source'] = [fields[3]=='/',fields[index+1],fields[index+2].split(':/')[-1]==os.environ.get('WORKSPACE_HOME_VOLUME')]
print(json.dumps(report))
"""


def metadata():
    pod, = web.read('pods', '-n', web.NS, '-l', 'app=coder-workspace')['items']
    web.require(pod['metadata']['namespace'] == web.NS and
                pod['spec']['securityContext']['runAsUser'] == 31101, 'unexpected QA user')
    result = web.svc.k('-n', web.NS, 'exec', pod['metadata']['name'], '-c', 'dev', '--',
                       '/usr/bin/python3', '-IB', '-c', METADATA)
    print('QA home, mount and ownership', json.loads(result))


def trial(check):
    os.umask(0o077)
    web.require(web.svc.k('config', 'current-context') == web.CONTEXT, 'wrong cluster')
    web.FOLDER.mkdir(parents=True, exist_ok=True)
    with (web.workspace.trial.t.folder / 'trial.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        web.trial('verify', 'cpu', extra_check=check)


if __name__ == '__main__':
    trial(lambda session, env: metadata())

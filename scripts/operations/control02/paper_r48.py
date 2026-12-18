"""R48 app exchange. No DB changes or paper writes."""
import base64
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import time

here = Path(__file__).resolve().parent
r = runpy.run_path(str(here / 'paper_r47.py'))
check, cloud = r['check'], r['cloud']
old = 'e7c8c7a9d7add3522eac35ededa437e8f707c267'
new = '4b0be6f67c2eeb7596aaaf9b34cede8af09ec9b8'
changes = {'appinfo/routes.php', 'lib/Controller/V2Controller.php',
           'js/r46/workspace.js', 'css/r46/workspace.css'}


def manifest():
    before, after, files = {}, {}, {}
    for src, path in runpy.run_path(str(here / 'paper_v2_probe.py'))['apps']():
        if not path.startswith('lab_papers/'):
            continue
        rel = path.split('/', 1)[1]
        a, b = [subprocess.check_output(['git', 'show', rev + ':' + r['app'] + rel],
                                        cwd=r['root']) for rev in (old, new)]
        before[rel] = hashlib.sha256(a).hexdigest()
        after[rel] = hashlib.sha256(b).hexdigest()
        if a != b:
            files[rel] = base64.b64encode(b).decode()
    check(set(files) == changes, 'unexpected release delta')
    return json.dumps([before, after, files]).encode()


def exchange(mode):
    script = r['swap'].replace('.r47-66aed2d1', '.r48-4b0be6f6')
    subprocess.run(cloud + ['python3', '-IB', '-c', script, mode],
                   check=True, input=manifest(), timeout=40)
    if mode == 'stage':
        for path in sorted(changes):
            if path.endswith('.php'):
                subprocess.run(cloud + ['php', '-l', 'custom_apps/.r48-4b0be6f6/papers/' + path],
                               check=True, timeout=20)
    if mode in ('switch', 'restore'):
        subprocess.run(cloud + ['php', 'occ', 'config:app:set', 'theming', 'cachebuster',
                                '--value=' + str(int(time.time()))], check=True, timeout=30)
    if mode in ('switch', 'verify', 'restore'):
        routes = subprocess.check_output(cloud + ['php', 'occ', 'router:list', 'lab_papers'],
                                         timeout=30)
        check(b'/submit' in routes and (b'/withdraw' in routes) == (mode != 'restore'), 'route mismatch')
        print('PASS routes')


def inspect():
    tools = runpy.run_path(str(here / 'paper_v2_release.py'))
    tools['verify']()
    for account, roles in tools['identities']():
        teacher = tools['v']['teacher'] in roles
        scope = 'review' if teacher else 'mine'

        def probe(session, user):
            check(user['id'] == tools['uid'](account), 'identity changed')
            response = session.get(tools['nc']+'/apps/lab_papers/api/v2/papers',
                                   params={'scope': scope, 'limit': 100}, timeout=20)
            response.raise_for_status()
            rows = response.json()['data']['items']
            for row in rows:
                owner = row['owner']['uid'] == user['id']
                allowed = owner and row['state'] == 'review' and tools['v']['student'] in roles
                check(('withdraw' in row['actions']) == allowed, 'unexpected withdrawal permission')
            print('PASS', account['username'], scope, 'review count',
                  sum(row['state']=='review' for row in rows))
        check(tools['pilot']['login'](account, 1, tools['nc']+'/apps/user_oidc/code', probe)
              is not None, 'session check failed')


if __name__ == '__main__':
    mode, = sys.argv[1:]
    check(mode in ('stage','switch','verify','restore','accept'), 'unknown action')
    r['verify_portal']()
    exchange('verify' if mode == 'accept' else mode)
    if mode == 'accept':
        inspect()

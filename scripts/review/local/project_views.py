"""End-to-end WebDAV through Nextcloud, without a real Home, NAS or cluster."""

from contextlib import ExitStack, contextmanager
import hashlib
import json
from pathlib import Path
import runpy
import secrets
import socket
import sqlite3
import ssl
import subprocess
import tempfile
import time
from xml.etree import ElementTree

import requests

from .isolated import ROOT, environment
from .paper_flow import Papers

DAV = ROOT / 'deploy/coder-candidate/r50/cloud'
CONTROL = ROOT / 'scripts/operations/r76/views.php'
SID = '2' * 32
DNS = 'exchange-dav-' + SID + '.coder-u-11111111-2222-3333-4444-555555555555.svc'
RESOLVE = DNS + ':8443:127.0.0.1'
RUN = 'aaaaaaaa-1111-4222-a333-444444444444'
ISSUE = runpy.run_path(str(CONTROL.parents[1] / 'dav_tls.py'))['issue']


def verify_rotation(app, original, personal):
    """Switch, repeat, reject stale state, and restore without reading credentials."""
    host = 'https://' + DNS + ':8443/student'
    if not personal:
        ca = app.root / ('exchange-' + SID + '.crt')
        ca.write_text(original)
        app.occ('security:certificates:import', str(ca))
        app.occ('lab_exchange_dav:allow', '--user=student', '--host-url=' + host, '--root=/' + SID)

    def renew(previous, following, ok=True):
        test = subprocess.run(
            [*app.php, CONTROL.parents[1] / 'dav_authority.php'],
            cwd=app.web,
            env=app.env,
            text=True,
            input=json.dumps([DNS, personal, previous, following]),
            capture_output=True,
            timeout=35,
        )
        if (test.returncode == 0 and test.stdout.strip() == 'ok') != ok:
            raise RuntimeError(
                f'certificate change personal={personal} expected={ok} exit={test.returncode}'
            )

    namespace = DNS.split('.')[1]
    fresh, stale = [ISSUE(SID, namespace)['ca.pem'].decode() for _ in range(2)]
    renew(original, original)
    renew(original, ISSUE('4' * 32, namespace)['ca.pem'].decode(), False)
    renew(original, fresh)
    renew(original, fresh)
    renew(original, stale, False)
    renew(fresh, original)
    renew(original, original)
    if not personal:
        app.occ('lab_exchange_dav:revoke', '--user=student', '--host-url=' + host, '--root=/' + SID)
    print(f'PASS Nextcloud CA renewal, retry, mismatch and rollback personal={personal}', flush=True)


@contextmanager
def backend(app, secret):
    with tempfile.TemporaryDirectory(prefix='project-dav-') as path:
        root = Path(path)
        binary = root / 'fixture'
        identity = ISSUE(SID, DNS.split('.')[1])
        ca = identity['ca.pem'].decode()
        (root / 'server.crt').write_bytes(identity['tls.crt'])
        (root / 'server.key').write_bytes(identity['tls.key'])
        tls = ssl.create_default_context(cadata=ca)
        subprocess.run(
            ['go', 'build', '-o', binary, './tests/projectserver'],
            cwd=DAV,
            env=environment(),
            check=True,
            timeout=120,
        )
        config = dict(
            storage_id=SID,
            nc_uid='student',
            username='student',
            enabled=True,
            generation=1,
            password_sha256=hashlib.sha256(secret.encode()).hexdigest(),
        )
        (root / 'auth.json').write_text(json.dumps(config))
        home = root / 'home'
        (home / 'LabRuns' / RUN / 'project').mkdir(parents=True)
        service = subprocess.Popen([binary], cwd=root, env=environment())
        try:
            for _ in range(60):
                if service.poll() is not None:
                    raise RuntimeError('project fixture failed to start')
                try:
                    with socket.create_connection(('127.0.0.1', 8443), timeout=1) as conn:
                        with tls.wrap_socket(conn, server_hostname=DNS):
                            break
                except OSError:
                    time.sleep(0.05)
            else:
                raise RuntimeError('project fixture timed out')
            yield home, ca
        finally:
            service.terminate()
            service.wait(timeout=10)


def verify_picker(app):
    url = app.base + '/index.php/apps/portal_link/pick/'
    with ExitStack() as sessions:
        student = Papers(app, 'student', sessions).web
        page = student.get(url + 'project/' + RUN, params={'drive': 'projects'}, timeout=15)
        if (
            page.status_code != 200
            or 'data-drive="projects"' not in page.text
            or 'class="pick-drives"' in page.text
        ):
            raise RuntimeError('folder picker displays an unselected drive')
        fields = dict(purpose='project', drive='projects', path='demo')
        current = student.get(url + 'project/' + RUN, params={'drive': 'projects', 'picker': 2}, timeout=15)
        if current.status_code != 200 or 'id="pick-root"' not in current.text:
            raise RuntimeError('project root control missing')
        restricted = student.get(url + 'input/' + RUN,
                                 params={'drive': 'projects', 'picker': 2, 'sources': 'exchange,foreign'}, timeout=15)
        if restricted.status_code != 200 or 'data-drive="projects"' in restricted.text or 'data-drive="exchange"' in restricted.text:
            raise RuntimeError('picker source filter can only narrow the real grants')
        top = student.post(url + 'list', data=dict(fields, picker=2, path=''), timeout=15).json()
        if {'name': 'train.py', 'type': 'script'} not in top['items']:
            raise RuntimeError('single script missing')
        nested = student.post(url + 'list', data=dict(fields, picker=2, path='nested'), timeout=15).json()
        if nested.get('script') != 'src/fit.py' or not nested.get('requirements'):
            raise RuntimeError('nested script or dependency hint missing')
        result = student.post(url + 'list', data=fields, timeout=15)
        if (
            result.status_code != 200
            or result.json().get('script') != 'train.py'
            or not result.json()['requirements']
        ):
            raise RuntimeError(f'folder picker did not detect the project ({result.status_code})')
        if student.post(url + 'list', data=dict(fields, drive='exchange'), timeout=15).status_code != 404:
            raise RuntimeError('unavailable exchange was not rejected')
        peer = Papers(app, 'peer', sessions).web
        if peer.post(url + 'list', data=fields, timeout=15).status_code != 404:
            raise RuntimeError('peer could use project picker')
        print(
            'PASS independent Cloud picker, entry script, requirements, peer and absent exchange',
            flush=True,
        )


def copy_paper_files(app, project, output):
    """Import through Nextcloud node IDs, then verify independent copies after unmount."""
    with ExitStack() as sessions:
        owner = Papers(app, 'student', sessions)
        peer = Papers(app, 'peer', sessions)
        other = peer.call('/papers', {'title': '他人独立草稿', 'authors[]': 'Peer'}, status=201)
        paper = owner.call('/papers', {'title': '项目文件导入验证', 'authors[]': 'Student'}, status=201)
        url = '/papers/' + paper['id']
        copies = []
        for source, category in (('我的项目/train.py', '04-实验代码'), (output, '06-实验结果')):
            props = owner.web.request(
                'PROPFIND', app.base + '/remote.php/dav/files/student/' + source, timeout=20,
                allow_redirects=False, headers={'Depth': '0', 'Content-Type': 'application/xml'},
                data=b'<d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">'
                     b'<d:prop><oc:fileid/></d:prop></d:propfind>',
            )
            if props.status_code != 207:
                raise RuntimeError('cannot list import source')
            node = ElementTree.fromstring(props.content).findtext('.//{http://owncloud.org/ns}fileid')
            body = {'nodeId': node, 'path': category + '/' + source.split('/')[-1], 'version': paper['version']}
            peer.call(url + '/files/import', body, status=403)
            peer.call('/papers/' + other['id'] + '/files/import', body, status=403)
            owner.call(url + '/files/import', {**body, 'version': 2}, status=409)
            imported = owner.call(url + '/files/import', body)
            copies.append((imported['fileId'], project if category.startswith('04') else b'training-output'))
    return url, copies


def verify_paper_copies(app, url, copies):
    with ExitStack() as sessions:
        owner = Papers(app, 'student', sessions)
        for file_id, expect in copies:
            content = owner.call(url + '/download', params={'fileId': file_id}, download=True)
            if content != expect:
                raise RuntimeError('paper attachment changed with source file')
    print('PASS independent draft copies of project code and a training result after revocation', flush=True)


def verify_views(app):
    secret = secrets.token_hex(32)
    host = 'https://' + DNS + ':8443/student'

    def control(action, expected, status=0):
        request = [
            action,
            'student',
            None,
            SID,
            host,
            secret if action == 'enable' else None,
            ca if action == 'enable' else None,
        ]
        result = subprocess.run(
            [*app.php, CONTROL],
            cwd=app.web,
            env=app.env,
            text=True,
            input=json.dumps(request),
            capture_output=True,
            timeout=45,
        )
        if result.returncode != status or result.stdout.strip() != expected:
            raise RuntimeError(
                f'project mount {action} returned code {result.returncode}, expected {status}'
            )

    def encrypted(present):
        db = app.root / 'data/owncloud.db'
        with sqlite3.connect('file:' + str(db) + '?mode=ro', uri=True) as conn:
            row = conn.execute(
                'SELECT configvalue FROM oc_appconfig WHERE appid=? AND configkey=?',
                ('lab_exchange_dav', 'projects-' + SID),
            ).fetchone()
            if bool(row) != present or (row and secret in str(row[0])):
                raise RuntimeError('unexpected stored credential state')

    with backend(app, secret) as (home, ca), requests.Session() as session:
        session.trust_env = False

        def dav(method, path, codes, body=None, user='student'):
            response = session.request(
                method,
                app.base + '/remote.php/dav/files/' + user + '/' + path,
                auth=(user, app.passwords[user]),
                headers={'Depth': '1'},
                data=body,
                timeout=15,
                allow_redirects=False,
            )
            if response.status_code not in codes:
                raise RuntimeError(
                    f'fixture {method} {path} expected {codes}, received {response.status_code}'
                )
            return response.content

        control('check', 'off')
        dav('MKCOL', '我的项目', (201,))
        control('enable', '', 14)
        encrypted(False)
        dav('DELETE', '我的项目', (204,))
        control('enable', 'enabled')
        verify_rotation(app, ca, True)
        encrypted(True)
        control('refresh', 'active')
        control('enable', 'active')
        dav('PROPFIND', '我的实验文件', (404,))
        dav('PROPFIND', '我的项目', (404,), user='peer')
        dav('PROPFIND', '训练结果', (404,), user='peer')
        code = b"print('local-test')\n"
        dav('PUT', '我的项目/train.py', (201,), code)
        project = home / 'projects/train.py'
        if project.read_bytes() != code or dav('GET', '我的项目/train.py', (200,)) != code:
            raise RuntimeError('project upload differs from the Home file')
        code += b'# updated\n'
        dav('PUT', '我的项目/train.py', (204,), code)
        if project.read_bytes() != code:
            raise RuntimeError('project update not visible in Home')
        (home / 'projects/.env').write_bytes(b'dummy')
        (home / 'projects/venv').mkdir()
        if any(item in dav('PROPFIND', '我的项目', (207,)) for item in (b'.env', b'venv')):
            raise RuntimeError('hidden or environment path exposed')
        dav('MKCOL', '我的项目/demo', (201,))
        dav('PUT', '我的项目/demo/train.py', (201,), code)
        dav('PUT', '我的项目/demo/requirements.txt', (201,), b'numpy\\n')
        dav('MKCOL', '我的项目/nested', (201,))
        dav('MKCOL', '我的项目/nested/src', (201,))
        dav('PUT', '我的项目/nested/src/fit.py', (201,), code)
        dav('PUT', '我的项目/nested/requirements.txt', (201,), b'numpy\n')
        verify_picker(app)
        result = home / 'LabRuns' / RUN / 'project' / 'output.txt'
        result.write_bytes(b'training-output')
        path = '训练结果/' + RUN + '/output.txt'
        if dav('GET', path, (200,)) != result.read_bytes():
            raise RuntimeError('training output download failed')
        dav('PUT', path, (403, 405), b'changed')
        copies = copy_paper_files(app, code, path)
        code += b'# later edit\n'
        dav('PUT', '我的项目/train.py', (204,), code)
        control('off', 'off')
        control('off', 'off')
        encrypted(False)
        dav('GET', '我的项目/train.py', (404,))
        dav('GET', path, (404,))
        verify_rotation(app, ca, False)
        verify_paper_copies(app, *copies)
        if result.read_bytes() != b'training-output' or project.read_bytes() != code:
            raise RuntimeError('grant removal affected files')
        print(
            'PASS real Nextcloud independent project upload, update, read-only output, conflict, peer and revocation',
            flush=True,
        )

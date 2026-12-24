"""QA-only round trip through Nextcloud. No direct filesystem or database writes."""
from urllib.parse import quote
from xml.etree import ElementTree
import json
import re

CLOUD = 'https://cloud.lab.apple1ab.site'
OWNER = '5453e237-fd55-41db-9610-4eb255ae3283'
MOUNT = '我的实验文件'


def archive_completed(path):
    """Keep interrupted trials resumable. Rotate only a completely closed sample."""
    if path.exists():
        old = json.loads(path.read_text())
        if not all(old.get(k) is True for k in ('clean', 'deleted', 'revoked', 'cloud_removed', 'independent')):
            return
        if not re.fullmatch('r58-[a-f0-9]{10}', old.get('name', '')):
            raise RuntimeError('unrecognized QA receipt')
        destination = path.with_name('closed-' + old['name'] + '.json')
        if destination.exists():
            raise RuntimeError('receipt already exists')
        path.rename(destination)


def visit(t, fn):
    web = t.auth.cloud
    actor = t.w.a
    t.require(web['nc'] == CLOUD and actor['username'] == 'r44qaabf396' and t.owner == OWNER, 'QA identity')
    t.require(re.fullmatch('r58-[a-f0-9]{10}', t.g.name) and
              re.fullmatch('[a-f0-9]{24}', t.g.state['proof']), 'QA sample scope')

    def session(client, profile):
        uid = web['pilot']['mapped'](1, actor['idp_user_id'])
        t.require(profile['id'] == uid, 'wrong Cloud identity')
        client.headers['requesttoken'] = client.get(CLOUD + '/csrftoken', timeout=10).json()['token']
        client.headers['X-Requested-With'] = 'XMLHttpRequest'
        status, perms = web['props'](client, uid, MOUNT)
        t.require(status == 207 and 'C' in (perms or ''), 'missing QA exchange volume')
        root = CLOUD + '/remote.php/dav/files/' + quote(uid, safe='') + '/' + quote(MOUNT) + '/' + t.g.name
        fn(client, root)

    t.require(web['pilot']['login'](actor, 1, CLOUD + '/apps/user_oidc/code', session) is not None, 'QA Cloud login')


def with_browser(t, launch):
    def send(client, _):
        cookies = [dict(name=c.name, value=c.value, url=CLOUD, secure=True, httpOnly=c.has_nonstandard_attr('HttpOnly'))
                   for c in client.cookies if c.domain.lstrip('.') == 'cloud.lab.apple1ab.site']
        t.require(cookies, 'no Cloud browser session')
        launch(cookies)

    visit(t, send)


def sample(t, *, cleanup=False, script=None):
    state, check = t.g.state, t.require
    check(not state.get('cloud_removed'), 'previous sample closed')
    contents = {
        'train.py': (t.entrypoint(True) if script is None else script).encode(),
        'requirements.txt': b'boltons==24.0.0\n',
        t.relative_sample + '/proof.txt': state['proof'].encode(),
    }

    def run(client, root):
        def request(method, relative, **kw):
            path = root + ('/' + quote(relative) if relative else '')
            return client.request(method, path, timeout=25, allow_redirects=False, **kw)

        def status(response, expected):
            check(response.status_code == expected, 'Cloud sample ' + response.request.method +
                  ' HTTP ' + str(response.status_code))
            return response

        def directory(relative):
            response = status(request('PROPFIND', relative, headers={'Depth': '1'}), 207)
            doc = ElementTree.fromstring(response.content)
            return len(doc.findall('{DAV:}response')) - 1

        new = {'If-None-Match': '*'}
        if not cleanup:
            for relative in ('', t.relative_sample):
                if relative not in state.get('cloud_dirs', []):
                    status(request('MKCOL', relative, headers=new), 201)
                    t.g.save(cloud_dirs=state.get('cloud_dirs', []) + [relative])
            for name, data in contents.items():
                if name not in state.get('cloud_files', []):
                    status(request('PUT', name, data=data, headers=new), 201)
                    t.g.save(cloud_files=state.get('cloud_files', []) + [name])
        check(state.get('cloud_dirs') == ['', t.relative_sample] and
              state.get('cloud_files') == list(contents), 'unregistered QA files')
        for name, data in contents.items():
            if name in state.get('cloud_deleted', []):
                continue
            response = status(request('GET', name), 200)
            check(response.content == data, 'QA file changed')
            if cleanup:
                etag = response.headers.get('ETag')
                check(etag and etag != '*', 'missing QA file version')
                status(request('DELETE', name, headers={'If-Match': etag}), 204)
                t.g.save(cloud_deleted=state.get('cloud_deleted', []) + [name])

        if not cleanup:
            check(directory('') == 3 and directory(t.relative_sample) == 1, 'unexpected files in QA sample')
            t.g.save(installed=True)
            print('PASS QA Nextcloud project, requirements and nested private input written and read back')
            return

        for relative in reversed(state['cloud_dirs']):
            if relative not in state.get('cloud_deleted', []):
                check(directory(relative) == 0, 'stop at nonempty folder')
                status(request('DELETE', relative), 204)
                t.g.save(cloud_deleted=state.get('cloud_deleted', []) + [relative])
        status(request('PROPFIND', '', headers={'Depth': '0'}), 404)
        t.g.save(cloud_removed=True)
        print('PASS removed only the original Nextcloud sample after checking its contents and versions')

    visit(t, run)

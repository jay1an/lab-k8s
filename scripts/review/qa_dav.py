"""Authenticated Nextcloud checks limited to the one designated QA account."""

import json
from pathlib import Path
import subprocess
from urllib.parse import quote, unquote
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
BASE = 'https://cloud.lab.apple1ab.site'
QA = '5453e237-fd55-41db-9610-4eb255ae3283'
PROJECTS = '我的项目'
RESULTS = '训练结果'


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


class Files:
    def __init__(self, session, profile, expected_uid):
        self.uid = profile['id']
        require(self.uid == expected_uid, 'not QA')
        self.session = session
        self.session.headers['requesttoken'] = session.get(
            BASE + '/csrftoken', timeout=15, allow_redirects=False
        ).json()['token']
        self.session.headers['X-Requested-With'] = 'XMLHttpRequest'
        self.base = BASE + '/remote.php/dav/files/' + self.uid + '/'

    def call(self, method, path, expected, **kw):
        response = self.session.request(
            method, self.base + quote(path, safe='/'), allow_redirects=False, timeout=45, **kw
        )
        print(method, 'HTTP', response.status_code)
        require(response.status_code in expected, 'unexpected response for ' + method)
        return response

    def exists(self, path):
        return self.call('PROPFIND', path, [207, 404], headers={'Depth': '0'}).status_code == 207

    def names(self, path):
        doc = self.call('PROPFIND', path, [207], headers={'Depth': '1'})
        return {
            unquote(i.text).rstrip('/').split('/')[-1]
            for i in ET.fromstring(doc.content).findall('{DAV:}response/{DAV:}href')
        } - {path.rsplit('/', 1)[-1]}

    def confirm(self, path, data):
        response = self.call('GET', path, [200])
        require(response.content == data, 'different file content')
        return response.headers['ETag']

    def cookies(self):
        cookies = [
            dict(
                name=c.name,
                value=c.value,
                url=BASE,
                secure=True,
                httpOnly=c.has_nonstandard_attr('HttpOnly'),
            )
            for c in self.session.cookies
            if c.domain.lstrip('.') == 'cloud.lab.apple1ab.site'
        ]
        require(cookies, 'Cloud login missing')
        return cookies

    def browser(self, script, **options):
        args = dict(cookies=self.cookies(), base=BASE, uid=self.uid, **options)
        subprocess.run(
            ['node', ROOT / 'scripts/review' / script],
            input=json.dumps(args),
            text=True,
            cwd=ROOT,
            check=True,
            timeout=100,
        )


def visit(account, cloud, action):
    require(
        account['username'] == 'r44qaabf396' and account['coder_user_id'] == QA and cloud['nc'] == BASE,
        'QA only',
    )
    expected_uid = cloud['pilot']['mapped'](1, account['idp_user_id'])

    def run(session, profile):
        action(Files(session, profile, expected_uid))
        return True

    require(
        cloud['pilot']['login'](account, 1, BASE + '/apps/user_oidc/code', run) is not None, 'Cloud login'
    )

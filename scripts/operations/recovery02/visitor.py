"""A very small browser inside the disposable Pod. All requests use the same local HTTPS route."""
import base64
import html
import json
import re
import secrets
from urllib.parse import urlencode, urljoin, urlsplit, quote

import portal_encoding
from . import kube, runtime
from .kube import require

PORTAL = 'https://' + runtime.CODER
CLOUD = 'https://' + runtime.CLOUD
ME = '/api/v2/lab/platform/me'
DRIVER = r'''
$r = json_decode(stream_get_contents(STDIN), true, flags: JSON_THROW_ON_ERROR);
$c = curl_init($r['url']);
$host = parse_url($r['url'], PHP_URL_HOST);
curl_setopt_array($c, [
    CURLOPT_PROXY => '', CURLOPT_RESOLVE => [$host.':443:127.0.0.1'],
    CURLOPT_FOLLOWLOCATION => false, CURLOPT_PROTOCOLS => CURLPROTO_HTTPS,
    CURLOPT_COOKIEJAR => '/tmp/session', CURLOPT_COOKIEFILE => '/tmp/session',
    CURLOPT_CAINFO => '/tmp/ca.pem', CURLOPT_SSL_VERIFYPEER => true, CURLOPT_SSL_VERIFYHOST => 2,
    CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 12, CURLOPT_CONNECTTIMEOUT => 2,
    CURLOPT_HTTPHEADER => $r['headers'], CURLOPT_MAXFILESIZE => 2*1024*1024,
]);
if ($r['form'] !== '') curl_setopt($c, CURLOPT_POSTFIELDS, $r['form']);
if ($r['dav']) curl_setopt($c, CURLOPT_CUSTOMREQUEST, 'PROPFIND');
if ($r['proof'] !== '') {
    curl_setopt($c, CURLOPT_CUSTOMREQUEST, 'PUT');
    curl_setopt($c, CURLOPT_POSTFIELDS, $r['proof']);
}
$b = curl_exec($c);
if ($b !== false && curl_getinfo($c, CURLINFO_PRIMARY_IP) !== '127.0.0.1') exit(2);
echo json_encode([curl_errno($c),curl_getinfo($c, CURLINFO_RESPONSE_CODE),
    curl_getinfo($c, CURLINFO_REDIRECT_URL),base64_encode($b ?: '')]);
'''


def destination(url, post=False):
    parts = urlsplit(url)
    require(parts.scheme == 'https' and parts.netloc in runtime.HOSTS
            and parts.path.startswith('/') and not parts.fragment
            and not re.search(r'[\x00-\x20\\]', url), 'unexpected recovery URL')
    if post:
        require(url.startswith(runtime.ISSUER + '/login-actions/authenticate?'), 'unexpected sign-in action')


class Browser:
    def __init__(self, ex):
        self.ex = ex

    def visit(self, url, *, form=None, dav=False, headers=(), proof=''):
        destination(url, post=form is not None)
        if proof:
            require(not form and not dav and self.ex.running()
                    and url.startswith(CLOUD + '/remote.php/dav/files/')
                    and re.fullmatch(r'/remote.php/dav/files/[0-9a-f]{64}/recovery-[a-f0-9]{32}\.txt',
                                     urlsplit(url).path)
                    and re.fullmatch('[a-f0-9]{64}', proof) and 'If-None-Match: *' in headers,
                    'refusing unexpected file test')
        payload = dict(url=url, headers=list(headers), form=urlencode(form or {}), dav=dav, proof=proof)
        raw = self.ex.execute('browser', 'php', '-r', DRIVER, data=json.dumps(payload).encode())
        err, code, redirect, body = json.loads(raw)
        require(err in (0, 7, 28), 'local HTTPS check failed, curl ' + str(err))
        return code, redirect, base64.b64decode(body, validate=True)

    def wait(self, name, url, status=200):
        def available():
            self.ex.running()
            code, _, _ = self.visit(url)
            return code == status

        kube.wait_for(available, 'isolated endpoint unavailable: ' + name, 90, 2)
        print('PASS local TLS', name, status, flush=True)

    def read(self, url, *, status=200, **kwargs):
        code, _, body = self.visit(url, **kwargs)
        require(code == status, 'unexpected HTTP response ' + str(code))
        return body

    def check_portal(self, files):
        self.wait('portal', PORTAL + '/lab/')
        for path, text in files.items():
            target = '' if path == 'index.html' else path
            url = PORTAL + '/lab/' + target
            require(self.read(url, headers=('Accept-Encoding: identity',)) == text.encode(), 'portal asset mismatch')
            if path.startswith('assets/'):
                zipped = self.read(url, headers=('Accept-Encoding: gzip',))
                require(portal_encoding.decode_one(zipped, portal_encoding.LIMIT) == text.encode(),
                        'portal compressed asset mismatch')
        require(json.loads(self.read(PORTAL + '/lab/identity-config.json')) == runtime.IDENTITY,
                'portal login settings changed')
        print('PASS portal HTML, identity, manifest and all active assets', flush=True)

    def login(self, account):
        url = PORTAL + '/api/v2/users/oidc/callback?redirect=%2Flab%2F'
        posted = False
        for _ in range(12):
            code, redirect, body = self.visit(url)
            if code == 200 and not posted and url.startswith(runtime.ISSUER + '/'):
                match = re.search(r'<form[^>]*action="([^"]+)"', body.decode())
                require(match, 'identity form missing')
                action = html.unescape(match[1])
                form = dict(username=account['username'], password=account['password'], credentialId='')
                code, redirect, _ = self.visit(action, form=form)
                posted = True
            require(code in (302, 303, 307) and redirect, 'sign-in failed, HTTP ' + str(code))
            url = urljoin(url, redirect)
            if posted and url.startswith(PORTAL + '/lab/'):
                break
        require(posted and url.startswith(PORTAL + '/lab/'), 'portal redirect missing')
        headers = ['Origin: ' + PORTAL]
        user = json.loads(self.read(PORTAL + '/api/v2/users/me', headers=headers))
        subject = json.loads(self.read(PORTAL + ME, headers=headers))['subject']
        require(user['id'] == subject['coder_user_id'] == account['coder_user_id']
                and user['username'] == account['username'] and subject['is_admin'] is False,
                'account mapping changed')
        print('PASS isolated Keycloak, Coder and Policy agree on the QA student', flush=True)


    def check_cloud(self, expected_id):
        self.wait('Cloud status', CLOUD + '/status.php')
        profile = CLOUD + '/ocs/v2.php/cloud/user?format=json'
        headers = ['OCS-APIRequest: true', 'Accept: application/json']
        self.read(profile, headers=headers, status=401)
        url = CLOUD + '/apps/user_oidc/login/1?redirectUrl=%2Fapps%2Flab_papers%2F'
        callback = False
        for _ in range(10):
            code, redirect, _ = self.visit(url)
            path = urlsplit(url).path
            if url.startswith(CLOUD + '/apps/user_oidc/code?'):
                callback = True
            if callback and url.startswith(CLOUD + '/') and path == '/apps/lab_papers/' and code == 200:
                break
            step = 'callback' if callback else ('Keycloak' if url.startswith(runtime.ISSUER) else 'discovery')
            require(code in (302, 303, 307) and redirect, 'Cloud ' + step + ' failed, HTTP ' + str(code))
            url = urljoin(url, redirect)
        else:
            raise kube.GuardError('Cloud paper destination missing')
        profile_data = json.loads(self.read(profile, headers=headers))['ocs']['data']
        require(profile_data['id'] == expected_id, 'unexpected Cloud subject')
        self.read(CLOUD + '/apps/lab_papers/api/v2/me', headers=headers)
        root = CLOUD + '/remote.php/dav/files/' + quote(expected_id, safe='') + '/'
        token = json.loads(self.read(CLOUD + '/csrftoken'))['token']
        headers = ['X-Requested-With: XMLHttpRequest', 'requesttoken: ' + token]
        props = self.read(root, dav=True, headers=[*headers, 'Depth: 0'], status=207)
        require(b'200 OK' in props, 'private Cloud folder unavailable')
        print('PASS Cloud anonymous denial, single sign-on, subject, paper entry and private DAV', flush=True)
        # The isolated Pod mounts no live storage. The random file is destroyed
        # with its RAM volume and cannot overwrite an existing item.
        name = root + 'recovery-' + secrets.token_hex(16) + '.txt'
        proof = secrets.token_hex(32)
        self.read(name, headers=[*headers, 'If-None-Match: *', 'Content-Type: text/plain'],
                  proof=proof, status=201)
        require(self.read(name, headers=headers) == proof.encode(), 'isolated DAV file mismatch')
        print('PASS isolated file upload and download agree', flush=True)

"""Anonymous HTTPS checks using the current client's DNS and trusted CA roots."""
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPSConnection
import json
import ssl
import time

from . import PORTAL, PORTAL_HASH, PORTAL_REVISION, check, observe

CODER = 'coder.lab.apple1ab.site'
CLOUD = 'cloud.lab.apple1ab.site'
IDP = 'idp.lab.apple1ab.site'
ISSUER = f'https://{IDP}/realms/lab-candidate'
ENTRY = '192.168.1.206'


def get(host, path):
    # No user login, cookies, redirects, system proxy or alternate address.
    conn = HTTPSConnection(host, timeout=6, context=ssl.create_default_context())
    try:
        conn.connect()
        ip = conn.sock.getpeername()[0]
        expiry = ssl.cert_time_to_seconds(conn.sock.getpeercert()['notAfter'])
        conn.request('GET', path, headers={'Cache-Control': 'no-cache'})
        response = conn.getresponse()
        return response.status, response.read(131072), ip, expiry
    finally:
        conn.close()


def certificate(key, label, address, expiry):
    expires = datetime.fromtimestamp(expiry, timezone.utc).date()
    yield check(key + '_entry', label + '地址', address == ENTRY, ENTRY,
                '当前连接未落在 02，请核对 DNS 和网关迁移记录', warning=True)
    yield check(key + '_tls', label + '证书', expiry - time.time() >= 14 * 86400,
                f'有效至 {expires} UTC', f'将在 {expires} UTC 到期，请核对 01 续期和 02 同步', warning=True)


def portal():
    status, page, ip, expiry = get(CODER, '/lab/')
    yield from certificate('portal', '门户', ip, expiry)
    yield check('portal', '门户首页', status == 200 and b'/lab/assets/' in page,
                '首页可用', f'返回 HTTP {status}，请检查网关和前端')
    status, body, _, _ = get(CODER, '/lab/build-metadata.json')
    expected = status == 200 and sha256(body).hexdigest() == PORTAL_HASH
    if expected:
        manifest = json.loads(body)
        files = {item['path']: item for item in manifest['files']}
        expected = (manifest['source_ref'] == PORTAL_REVISION and
                    sha256(page).hexdigest() == files['index.html']['sha256'])
    yield check('release', '前端版本', expected, PORTAL, '清单与首页不匹配，请检查发布记录或正在进行的切换')


def coder():
    status, body, *_ = get(CODER, '/api/v2/buildinfo')
    yield check('coder', 'Coder', status == 200 and bool(json.loads(body).get('version')),
                '可读取服务版本', f'返回 HTTP {status}，请检查 lab-coder-official')
    status, *_ = get(CODER, '/api/v2/lab/platform/me')
    yield check('login', '门户登录边界', status == 401, '未登录请求返回 401',
                f'返回 HTTP {status}，请检查网关的 Policy 路由')


def cloud():
    status, body, ip, expiry = get(CLOUD, '/status.php')
    yield from certificate('cloud', '网盘', ip, expiry)
    data = json.loads(body) if status == 200 else {}
    ready = data.get('installed') is True and data.get('maintenance') is False and data.get('needsDbUpgrade') is False
    yield check('nextcloud', 'Nextcloud', ready, '已安装，正常服务', '检查 lab-cloud、维护模式和数据库升级状态')


def identity():
    status, body, ip, expiry = get(IDP, '/realms/lab-candidate/.well-known/openid-configuration')
    yield from certificate('idp', '登录', ip, expiry)
    yield check('issuer', 'Keycloak', status == 200 and json.loads(body).get('issuer') == ISSUER,
                '统一登录地址匹配', '检查 Keycloak 和网关转发地址')


def access():
    for key, title, read in [('portal', '门户', portal), ('coder', 'Coder', coder),
                             ('cloud', '网盘', cloud), ('idp', '统一登录', identity)]:
        yield from observe(key + '_connection', title, read, '请检查校园网或 Tailscale、DNS 和 TLS 证书')

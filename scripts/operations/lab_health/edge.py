"""Anonymous HTTPS checks using the current client's DNS and trusted CA roots."""
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPSConnection
import json
import socket
import ssl
import time

from . import check, observe
from r71.versions import PORTAL_DIGEST, PORTAL_REVISION, PORTAL_SERIES

PORTAL_HASH = PORTAL_DIGEST.removeprefix('manifest:')
PORTAL = f'portal-{PORTAL_SERIES}-{PORTAL_HASH[:12]}'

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


def release_status(page, status, body):
    """Separate a mixed rollout from a consistent site checked with a different pin."""
    if status != 200:
        return False, f'发布清单返回 HTTP {status}，请核对网关和门户版本'
    try:
        manifest = json.loads(body)
        indexes = [item for item in manifest['files'] if item['path'] == 'index.html']
        index, = indexes
        checksum = index['sha256']
        revision = manifest['source_ref']
    except (KeyError, ValueError, TypeError):
        return False, '发布清单格式异常或缺少唯一的首页，请核对门户构建'
    if sha256(page).hexdigest() != checksum:
        return False, '清单与首页不匹配，请核对门户切换进度和缓存'
    digest = sha256(body).hexdigest()
    if digest != PORTAL_HASH:
        return False, f'首页符合线上清单 {digest[:12]}，与本地目标 {PORTAL_HASH[:12]} 不同，请核对代码版本和发布进度'
    if revision != PORTAL_REVISION:
        return False, '发布清单中的源码版本与本地记录不同，请核对目标提交'
    return True, PORTAL


def portal():
    status, page, ip, expiry = get(CODER, '/lab/')
    yield from certificate('portal', '门户', ip, expiry)
    yield check('portal', '门户首页', status == 200 and b'/lab/assets/' in page,
                '首页可用', f'返回 HTTP {status}，请检查网关和前端')
    status, body, _, _ = get(CODER, '/lab/build-metadata.json')
    matches, detail = release_status(page, status, body)
    yield check('release', '前端版本', matches, PORTAL, detail)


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


def connection_hint(error):
    if isinstance(error, socket.gaierror):
        return '域名解析失败，请核对实验室 DNS 和 Tailscale 连接'
    if isinstance(error, ssl.SSLCertVerificationError):
        return '证书校验失败，请核对本机时间、证书信任和网关续期状态'
    if isinstance(error, ssl.SSLError):
        return 'HTTPS 握手失败，请核对网关证书和客户端连接'
    if isinstance(error, TimeoutError):
        return '连接或读取超时，请核对内网、Tailscale 子网路由和网关响应'
    if isinstance(error, ConnectionRefusedError):
        return '连接被拒绝，请核对 02 的网关状态'
    if isinstance(error, (ValueError, TypeError, AttributeError)):
        return '入口响应格式异常，请核对服务版本和转发目标'
    return '请核对内网、Tailscale 和网关服务'


def access():
    for key, title, read in [('portal', '门户', portal), ('coder', 'Coder', coder),
                             ('cloud', '网盘', cloud), ('idp', '统一登录', identity)]:
        yield from observe(key + '_connection', title, read, connection_hint)


def main():
    """Entry point for the standalone client. No Kubernetes or local host checks."""
    import argparse
    from .report import output

    parser = argparse.ArgumentParser(description=f'实验室入口检查 · {PORTAL}。只读，不登录，不上传结果。')
    parser.add_argument('--json', action='store_true', help='输出便于比较的 JSON')
    args = parser.parse_args()
    return output(list(access()), args.json)

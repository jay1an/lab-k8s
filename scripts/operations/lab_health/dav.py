"""Match public DAV receipts to live bindings, optionally checking TLS from Cloud."""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import subprocess

from . import Result, observe

TARGET = Path(__file__).resolve().parents[3] / 'target'
SID = re.compile('[a-f0-9]{32}')
NS = re.compile('coder-u-[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}')
WINDOW = 21
LABEL = '个人网盘证书'


@dataclass(frozen=True)
class Endpoint:
    namespace: str
    sid: str
    generation: str
    projects_only: bool = False

    def __post_init__(self):
        if not (
            NS.fullmatch(self.namespace)
            and SID.fullmatch(self.sid)
            and re.fullmatch('[1-9][0-9]{0,17}', self.generation)
        ):
            raise ValueError('invalid DAV identity')

    @property
    def name(self):
        return 'exchange-dav-' + self.sid

    @property
    def host(self):
        return f'{self.name}.{self.namespace}.svc'


def journal(target=TARGET):
    return target / 'r79-operator' / 'private' / 'dav-renewal.json'


def active_endpoints(kube):
    modes = kube.rows(
        'namespaces',
        [
            '.metadata.name',
            r'.metadata.annotations.lab\.example/exchange-storage-id',
            r'.metadata.annotations.lab\.example/exchange-generation',
            r'.metadata.annotations.lab\.example/exchange-phase',
            r'.metadata.annotations.lab\.example/managed-cloud',
            r'.metadata.annotations.lab\.example/project-view-id',
        ],
        '-l',
        'lab.example/managed-by=lab-runtime',
    )
    services = kube.rows(
        'svc',
        [
            '.metadata.namespace',
            '.metadata.name',
            r'.spec.selector.lab\.example/storage-id',
            '.spec.type',
            '.spec.ports[*].port',
            '.spec.selector.app',
        ],
        '-A',
        '-l',
        'app=lab-exchange-dav',
    )
    bindings = {ns: data for ns, *data in modes}
    expected = {
        ns
        for ns, _, _, phase, mode, _ in modes
        if mode == 'projects-only' or (mode != 'none' and phase == 'ready')
    }
    seen = set()
    for ns, name, sid, kind, port, label in services:
        if (
            ns in seen
            or ns not in bindings
            or kind != 'ClusterIP'
            or port != '8443'
            or label != 'lab-exchange-dav'
            or name != 'exchange-dav-' + sid
        ):
            raise ValueError('unexpected DAV service')
        seen.add(ns)
        bound, generation, phase, mode, view = bindings[ns]
        if mode == 'projects-only' and view == sid and phase in ('', 'revoked'):
            yield Endpoint(ns, sid, '1', True)
        elif bound == sid and phase == 'ready' and not view and mode in ('', 'projects', 'exchange'):
            yield Endpoint(ns, sid, generation)
        else:
            raise ValueError('inactive or changed DAV service')
    if seen != expected:
        raise ValueError('missing or extra DAV service')


def openssl(*args):
    return subprocess.run(
        ['openssl', *args],
        capture_output=True,
        check=True,
        timeout=5,
        env={**os.environ, 'LC_ALL': 'C'},
        text=True,
    ).stdout


def certificate(path):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 8192:
        raise ValueError('invalid public certificate')
    data = path.read_text(encoding='ascii')
    if data.count('-----BEGIN') != 1 or 'PRIVATE KEY' in data:
        raise ValueError('not a single public certificate')
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(data)).hexdigest()


def expiry(path):
    line = openssl('x509', '-noout', '-enddate', '-in', path).strip()
    return int(ssl.cert_time_to_seconds(line.removeprefix('notAfter=')))


def leaf_name(leaf):
    lines = openssl('x509', '-noout', '-ext', 'subjectAltName', '-in', leaf).splitlines()
    if len(lines) != 2 or not lines[1].strip().startswith('DNS:'):
        raise ValueError('expected exactly one DNS identity')
    return lines[1].strip()[4:]


def receipt_folder(endpoint, target=TARGET):
    managed = target / 'r79-operator'
    if endpoint.projects_only:
        return managed / 'private' / ('projects-' + endpoint.sid)
    folder = managed / 'volumes' / endpoint.sid / endpoint.generation / 'dav-tls'
    if folder.exists() or endpoint.generation != '1':
        return folder
    # Early accounts predate the operator. Do not depend on names of users
    # or inspect credentials in historical acceptance directories.
    choices = [
        file.parent
        for file in target.glob('r50-*/dav-tls/tls.crt')
        if not file.is_symlink() and file.is_file() and leaf_name(file) == endpoint.host
    ]
    if len(choices) != 1:
        raise ValueError('DAV receipt missing or ambiguous')
    return choices[0]


@dataclass(frozen=True)
class Receipt:
    fingerprint: str
    until: int


def inspect(endpoint, folder, now):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError('invalid DAV directory')
    ca, leaf = folder / 'ca.pem', folder / 'tls.crt'
    certificate(ca)
    pin = certificate(leaf)
    if leaf_name(leaf) != endpoint.host:
        raise ValueError('DAV identity mismatch')
    openssl(
        'verify',
        '-CAfile',
        ca,
        '-no-CApath',
        '-no-CAstore',
        '-verify_hostname',
        endpoint.host,
        '-purpose',
        'sslserver',
        '-attime',
        str(now),
        leaf,
    )
    return Receipt(pin, min(expiry(ca), expiry(leaf)))


def connections(kube, endpoints):
    """TLS handshake only. Do not send HTTP requests, login or list files."""
    code = Path(__file__).with_name('dav_probe.php').read_text().removeprefix('<?php')
    for start in range(0, len(endpoints), 8):
        chunk = endpoints[start : start + 8]
        data = [[item.host, item.projects_only] for item in chunk]
        result = subprocess.run(
            [
                'kubectl',
                '--context',
                kube.context,
                '-n',
                'lab-cloud',
                'exec',
                '-i',
                'cloud-0',
                '-c',
                'app',
                '--',
                'php',
                '-r',
                code,
            ],
            input=json.dumps(data),
            capture_output=True,
            text=True,
            check=True,
            timeout=45,
        )
        pins = json.loads(result.stdout)
        if not isinstance(pins, list) or len(pins) != len(chunk):
            raise ValueError('incomplete TLS response')
        yield from pins


def status(receipts, now):
    if not receipts:
        return Result('dav_expiry', LABEL, 'ok', '当前没有已启用的文件服务')
    earliest = min(item.until for item in receipts)
    when = datetime.fromtimestamp(earliest, timezone.utc).date()
    if earliest <= now:
        return Result('dav_expiry', LABEL, 'fail', '存在过期证书，检查文件服务信任链')
    days = (earliest - now) // 86400
    detail = f'{len(receipts)} 份，最早 {when} UTC 到期，剩余 {days} 天'
    if earliest - now <= WINDOW * 86400:
        return Result('dav_expiry', LABEL, 'warn', detail + '，请安排换证')
    return Result('dav_expiry', LABEL, 'ok', detail)


def certificates(kube, *, connect=False, target=TARGET, at=None):
    if journal(target).exists() or journal(target).is_symlink():
        yield Result('dav_renewal', '个人网盘换证', 'fail', '换证未完成，请检查操作记录并继续或回退')
    now = int((at or datetime.now(timezone.utc)).timestamp())
    endpoints = list(active_endpoints(kube))
    receipts = [inspect(item, receipt_folder(item, target), now) for item in endpoints]
    yield status(receipts, now)
    if connect and endpoints:
        pins = list(connections(kube, endpoints))
        good = len(pins) == len(receipts) and all(
            pin == item.fingerprint for pin, item in zip(pins, receipts, strict=True)
        )
        yield Result(
            'dav_connection',
            '网盘内部 TLS',
            'ok' if good else 'fail',
            f'{len(pins)} 条服务链和证书指纹与本机记录一致'
            if good
            else '存在无法建立信任或证书不一致的连接，请核对当前绑定和换证状态',
        )


def verify_live():
    from .cluster import Cluster

    yield from observe(
        'dav_probe',
        LABEL,
        lambda: certificates(Cluster(), connect=True),
        '检查绑定、控制节点证书、有效期和网盘内连接',
    )

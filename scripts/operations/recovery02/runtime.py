"""Offline, isolated copies of 02's HTTP services. No Kubernetes client or host volumes in the Pod."""

from dataclasses import dataclass
from hashlib import sha256
import gzip
import json
import io
import re
import runpy
import shlex
import tarfile

import archive_disk
import portal_assets
import release_files
from r71 import versions
from r72 import hardware
from service_images import BASES

from . import exercise, kube
from .kube import require

CODER = 'coder.lab.apple1ab.site'
IDP = 'idp.lab.apple1ab.site'
CLOUD = 'cloud.lab.apple1ab.site'
HOSTS = (CODER, IDP, CLOUD)
REALM = 'lab-candidate'
ISSUER = 'https://' + IDP + '/realms/' + REALM
CADDY = 'a563843e11cbce39c557bd429ebb787d56f49d51d9bbb3292cd9b36b37a60cdf'
_stage = runpy.run_path(str(kube.OPS / 'control02/stage.py'))
STAGE, STAGE_PACK = _stage['images'], _stage['pack']
_cloud = runpy.run_path(str(kube.OPS / 'control02/cloud_runtime_target.py'))
CLOUD_MANIFESTS = {role: manifest for _, manifest, role in _cloud['images'].values()}
CLOUD_IMAGES = {role: _cloud['alias'](role, manifest) for role, manifest in CLOUD_MANIFESTS.items()}
CLOUD_IDS = {
    'app': 'sha256:8c7a370cc73365eaf42a3ec4f514d4aca1c2a19cb0bb437057180a95bdfdf493',
    'db': 'sha256:a3c40a6a77a9a545ed6d766860c45f82ab8bc254148266e56c4139f91beec635',
    'redis': 'sha256:bb8953020f6597e47d5d699a9910a25d77a69608dbd58e0f722940598ed85fc0',
    'web': 'sha256:6769dc3a703c719c1d2756bda113659be28ae16cf0da58dd5fd823d6b9a050ea',
}
IDENTITY = {
    'schema_version': 'lab.identity-runtime.v1', 'issuer': ISSUER, 'client_id': 'coder',
    'end_session_endpoint': ISSUER + '/protocol/openid-connect/logout',
    'post_logout_redirect_uri': 'https://' + CODER + '/lab/signed-out',
}


def verify_images(ex):
    pod = kube.get(ex.ns, 'pod', exercise.POD)
    require(pod['metadata']['uid'] == ex.uid, 'exercise changed')
    statuses = pod['status']['containerStatuses']
    actual = {item['name']: item['imageID'] for item in statuses}
    expected = {item['name']: item['image'] for item in ex.candidate['containers']}
    require(len(actual) == len(statuses) and actual.keys() == expected.keys(), 'missing or extra image status')
    for name, ref in expected.items():
        role = 'app' if name == 'browser' else name
        if role in CLOUD_IMAGES:
            # A local tag identifies the manifest, but CRI reports the platform config ID.
            require(ref == CLOUD_IMAGES[role] and actual[name] == CLOUD_IDS[role], 'wrong cached Cloud image')
        else:
            # The import repository name varies. Compare the complete digest, never a tag or prefix.
            digest = ref.partition('@')[2]
            require(re.fullmatch(r'sha256:[0-9a-f]{64}', digest) and actual[name].rsplit('@', 1)[-1] == digest,
                    'wrong cached platform image')
    print('PASS offline platform and Cloud image identities', flush=True)

# Deliberately no other environment variables from live workloads. All services
# wait for the operator to load their checked programs, inputs and local settings.
WAIT = '''set -eu
umask 077
while [ ! -s /tmp/start ]; do sleep 1; done
exec >/tmp/service.log 2>&1
. /tmp/start
rm /tmp/start
'''


@dataclass(frozen=True)
class Inputs:
    gateway: bytes
    policy: bytes
    resources: bytes
    files: dict


def pinned(folder, name, digest):
    data = release_files.read(folder / name, 64 << 20)
    require(sha256(data).hexdigest() == digest, 'offline binary mismatch')
    return data


def caddy_binary():
    archive_disk.check_volume()
    gateway = archive_disk.ROOT / 'recovery-02'
    archive_disk.check_private(gateway)
    return pinned(gateway, 'caddy', CADDY)


def inputs():
    archive_disk.check_volume()
    folder = archive_disk.ROOT / 'service-programs'
    archive_disk.check_private(folder)
    policy = versions.CURRENT.api
    dist = kube.ROOT / 'target/portal-builds' / versions.PORTAL_REVISION / 'dist'
    result = Inputs(
        caddy_binary(),
        pinned(folder, 'lab-policy-' + policy.source[:12], policy.digest),
        pinned(folder, 'lab-resources-' + hardware.READER_SOURCE[:12], hardware.READER),
        portal_assets.build(dist, versions.PORTAL_REVISION, versions.PORTAL_DIGEST),
    )
    print('PASS offline Caddy, Policy, Resources and', len(result.files), 'portal files', flush=True)
    return result


def sidecar(candidate, name, image, uid, command, *, memory=256, scratch=64, group=None, mounts=()):
    volume = name + '-tmp'
    candidate['volumes'].append(exercise.memory(volume, f'{scratch}Mi'))
    candidate['containers'].append({
        'name': name, 'image': image, 'imagePullPolicy': 'Never', 'command': ['sh', '-ec', WAIT + command],
        'resources': {'requests': {'cpu': '50m', 'memory': f'{min(memory // 2, 512)}Mi'},
                      'limits': {'cpu': '1500m', 'memory': f'{memory}Mi'}},
        'securityContext': {'runAsUser': uid, 'runAsGroup': uid if group is None else group,
                            'runAsNonRoot': True, 'readOnlyRootFilesystem': True,
                            'allowPrivilegeEscalation': False, 'capabilities': {'drop': ['ALL']}},
        'volumeMounts': [{'name': volume, 'mountPath': '/tmp'}, *mounts],
    })


def local_addresses(pod):
    pod['dnsPolicy'] = 'None'
    pod['dnsConfig'] = {'nameservers': ['127.0.0.1'], 'options': [
        {'name': 'attempts', 'value': '1'}, {'name': 'timeout', 'value': '1'}]}
    pod['hostAliases'] = [{'ip': '127.0.0.1', 'hostnames': list(HOSTS)}]
    pod['securityContext']['sysctls'] = [{'name': 'net.ipv4.ip_unprivileged_port_start', 'value': '0'}]


def gateway(pod):
    sidecar(pod, 'gateway', portal_assets.IMAGE, 101, 'exec /tmp/caddy run --config /tmp/Caddyfile',
            memory=290, scratch=115)


def sites():
    pod = exercise.spec()
    local_addresses(pod)
    pod['volumes'].append(exercise.memory('kc-data', '180Mi'))
    sidecar(pod, 'keycloak', STAGE['lab-idp-candidate'], 1000, f'''
exec /opt/keycloak/bin/kc.sh start --optimized --http-enabled=true --http-host=127.0.0.1 --http-port=8180 \
 --hostname-strict=true --hostname=https://{IDP} --proxy-headers=xforwarded \
 --db-url-host=127.0.0.1 --db-url-port=5432 --db-url-database=keycloak_candidate_r8 \
 --http-management-port=9000 --cache=local
''', group=0, memory=1250, scratch=160, mounts=[{'name': 'kc-data', 'mountPath': '/opt/keycloak/data'}])
    pod['volumes'].append(exercise.memory('runtime', '750Mi'))
    sidecar(pod, 'coder', STAGE['lab-coder-official'], 1000, f'''
exec /opt/coder server --disable-password-auth --external-auth-github-default-provider-enable=false \
 --oauth2-github-default-provider-enable=false --oidc-allow-signups=true --oidc-issuer-url={ISSUER} \
 --oidc-client-id=coder --oidc-email-domain=users.coder.invalid --oidc-scopes=openid,profile,email \
 --access-url=https://{CODER} --provisioner-daemons=0
''', memory=2280, scratch=1100, mounts=[{'name': 'runtime', 'mountPath': '/opt/lab/runtime'}])
    sidecar(pod, 'portal', portal_assets.IMAGE, 101, 'exec nginx -p /tmp/ -c /tmp/nginx.conf -g "daemon off;"')
    gateway(pod)
    sidecar(pod, 'policy', BASES['lab-policy'], 10000, 'exec /tmp/app', memory=350)
    sidecar(pod, 'resources', BASES['lab-resources'], 10000, 'exec /tmp/app')
    # The curl driver has no mounted user data, not even the restored files.
    sidecar(pod, 'browser', CLOUD_IMAGES['app'], 99, 'exec sleep 1800', memory=160)
    return pod


def image_inventory():
    """Offline application images for a replacement host, independent of the old node and secrets."""
    # Gateway and HTTP client are test roles reusing the portal and Cloud images.
    platform = {item['name']: item['image'] for item in sites()['containers']
                if item['name'] not in ('gateway', 'browser')}
    require(all(re.fullmatch(r'[^@\s]+@sha256:[a-f0-9]{64}', ref) for ref in platform.values()),
            'platform image not pinned')
    require(CLOUD_IMAGES.keys() == CLOUD_IDS.keys(), 'incomplete Cloud image catalog')
    return {'platform': platform, 'cloud': {
        role: {'reference': ref, 'manifest': CLOUD_MANIFESTS[role], 'config': CLOUD_IDS[role]}
        for role, ref in CLOUD_IMAGES.items()
    }}


def write(ex, name, filename, data, *, executable=False):
    require(re.fullmatch(r'[a-zA-Z][a-zA-Z0-9._-]+', filename), 'invalid destination')
    ex.execute(name, 'sh', '-ec', '''
        umask 077
        test ! -e "$1"
        cat > /tmp/partial
        test -s /tmp/partial
        chmod "$2" /tmp/partial
        mv /tmp/partial "$1"
    ''', 'copy', '/tmp/' + filename, '700' if executable else '600', data=data, timeout=90)


def launch(ex, name, **env):
    require(all(re.fullmatch(r'[A-Z][A-Z0-9_]*', key) for key in env), 'invalid recovery setting')
    config = {'HOME': '/tmp', **env}
    settings = ''.join('export ' + key + '=' + shlex.quote(value) + '\n' for key, value in config.items())
    write(ex, name, 'start', settings.encode())


def portal_archive(files, *, compressed=None):
    """Create the same static tree as the projected volume, including mixed releases."""
    assets = {path for path in files if path.startswith('assets/')}
    compressed = assets if compressed is None else compressed
    require(compressed <= assets, 'unexpected compressed file')
    buf = io.BytesIO()
    with tarfile.open(mode='w', fileobj=buf) as archive:
        for path, text in files.items():
            require(path in portal_assets.ENTRY or (path.startswith('assets/') and
                    portal_assets.FILENAME.fullmatch(path[7:])), 'invalid portal path')
            content = text.encode()
            if path in compressed:
                content = gzip.compress(content, compresslevel=9, mtime=0)
                path += '.gz'
            entry = tarfile.TarInfo('html/' + path)
            entry.size = len(content)
            archive.addfile(entry, io.BytesIO(content))
        identity = json.dumps(IDENTITY).encode()
        entry = tarfile.TarInfo('html/identity-config.json')
        entry.size = len(identity)
        archive.addfile(entry, io.BytesIO(identity))
    return buf.getvalue()

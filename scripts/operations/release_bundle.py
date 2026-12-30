"""Offline non-root application releases for the lab's disconnected Kubernetes nodes.

Use only for reviewed, static Linux amd64 executables. No registry, host filesystem,
cluster credentials in containers, or writable shared storage is needed. Immutable
parts remain available across restarts. Each revision has its own digest.
"""

import base64
import copy
import gzip
import hashlib
import json
import os
import re
import secrets
import subprocess
import time
import zlib

context = 'kubernetes-admin@lab-gpu-cloud'
chunk_size = 768 * 1024
name_re = re.compile(r'[a-z][a-z0-9-]{1,32}')
base = '/opt/lab-release'
installer = r"""set -eu
umask 077
cat /parts/chunk-* > /out/app.gz
printf '%s  %s\n' "$1" /out/app.gz | sha256sum -c -
gzip -dc /out/app.gz > /out/app
rm /out/app.gz
printf '%s  %s\n' "$2" /out/app | sha256sum -c -
chmod 500 /out/app
"""


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def k(*args, obj=None):
    proc = subprocess.run(
        ['kubectl', '--context=' + context, *args],
        input=json.dumps(obj) if obj is not None else None,
        capture_output=True,
        text=True,
        timeout=205,
    )
    if proc.returncode:
        # kubectl errors can echo the entire object including env and binary data.
        error = proc.stderr.strip().splitlines()
        message = error[0].split('{')[0][:160] if error else 'kubectl failure'
        raise RuntimeError(str(args[:3]) + ' ' + message)
    return proc.stdout.strip()


def sha(data):
    return hashlib.sha256(data).hexdigest()


MAX_EXECUTABLE = 48 * 1024 * 1024
MAX_PACKED = 12 * 1024 * 1024


def go_environment(source=None):
    # A maintainer's tags, target architecture and user-wide go env can change
    # bytes even for identical Git inputs. Reuse only the offline cache paths.
    keep = ('PATH', 'HOME', 'TMPDIR', 'XDG_CACHE_HOME', 'GOCACHE', 'GOMODCACHE', 'GOPATH', 'GOMAXPROCS')
    source = os.environ if source is None else source
    env = {key: source[key] for key in keep if key in source}
    env.update(GOENV='off', GOPROXY='off', GOTOOLCHAIN='local', GOWORK='off',
               GOOS='linux', GOARCH='amd64', GOAMD64='v1', CGO_ENABLED='0')
    return env


def build_static(go, program, output, *, cwd, timeout, env=None):
    """Use the same offline tool settings for central programs and both personal DAV services."""
    subprocess.run(
        [go, 'build', '-buildvcs=false', '-trimpath', '-ldflags=-s -w', '-o', output, program],
        cwd=cwd, env=go_environment(env), check=True, timeout=timeout,
    )


def unpack(packed: bytes) -> bytes:
    """Accept exactly the single gzip stream consumed by install-release."""
    require(len(packed) < MAX_PACKED, 'packed release too large')
    stream = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS)
    try:
        data = stream.decompress(packed, MAX_EXECUTABLE + 1)
    except zlib.error as exc:
        raise RuntimeError('invalid release archive') from exc
    require(len(data) <= MAX_EXECUTABLE, 'executable too large')
    require(
        stream.eof and not stream.unused_data and not stream.unconsumed_tail,
        'incomplete release or trailing bytes',
    )
    return data


class Release:
    """An executable and its immutable compressed distribution.

    The template verifies both digests. New builds use the local compressor.
    A restore must preserve the original gzip bytes, including their header.
    """

    def __init__(self, ns, app, data, expected, *, archived=False):
        owner_dav = app == 'dav' and re.fullmatch(r'coder-u-[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}', ns)
        require((name_re.fullmatch(ns) or owner_dav) and name_re.fullmatch(app), 'unexpected application')
        executable = unpack(data) if archived else data
        require(
            sha(executable) == expected
            and executable.startswith(b'\x7fELF\x02\x01')
            and executable[18:20] == b'>\0',
            'wrong executable',
        )
        packed = data if archived else gzip.compress(data, compresslevel=6, mtime=0)
        require(len(packed) < MAX_PACKED, 'use an OCI release for this size')
        self.ns = ns
        self.app = app
        self.digest = expected
        self.packed = sha(packed)
        self.key = app + '-' + self.packed[:14]
        self.parts = [packed[i : i + chunk_size] for i in range(0, len(packed), chunk_size)]
        self.tags = {'lab.example/release': self.key, 'app.kubernetes.io/managed-by': 'lab-release'}

    def config_map(self, index):
        return {
            'apiVersion': 'v1',
            'kind': 'ConfigMap',
            'immutable': True,
            'metadata': {'name': f'{self.key}-{index:02d}', 'namespace': self.ns, 'labels': self.tags.copy()},
            'binaryData': {f'chunk-{index:02d}': base64.b64encode(self.parts[index]).decode()},
        }

    def verify_part(self, index, live):
        body = self.config_map(index)
        meta = live.get('metadata', {})
        require(
            live.get('apiVersion') == 'v1'
            and live.get('kind') == 'ConfigMap'
            and live.get('immutable') is True
            and live.get('binaryData') == body['binaryData']
            and not live.get('data')
            and not meta.get('deletionTimestamp')
            and all(meta.get(key) == value for key, value in body['metadata'].items()),
            'release part identity mismatch',
        )

    def install(self, *, dry=True):
        for i in range(len(self.parts)):
            body = self.config_map(i)
            name = body['metadata']['name']
            cur = k('-n', self.ns, 'get', 'configmap', name, '--ignore-not-found', '-o', 'json')
            if not cur:
                cur = k(
                    'create', '--dry-run=' + ('server' if dry else 'none'), '-o', 'json', '-f', '-', obj=body
                )
            self.verify_part(i, json.loads(cur))
        print('PASS immutable release parts', self.key, len(self.parts), 'dry-run' if dry else 'installed')

    def template(self, original):
        result = copy.deepcopy(original)
        spec = result['spec']
        (c,) = spec['containers']
        sc = spec['securityContext']
        require(
            c['name'] == self.app
            and c['imagePullPolicy'] in ('Never', 'IfNotPresent')
            and re.fullmatch(r'.+@sha256:[a-f0-9]{64}', c['image'])
            and sc.get('runAsNonRoot')
            and sc.get('runAsUser', 0) > 0
            and sc['runAsGroup'] > 0
            and c['securityContext'].get('allowPrivilegeEscalation') is False
            and c['securityContext'].get('readOnlyRootFilesystem')
            and not spec.get('hostNetwork')
            and not any('hostPath' in v for v in spec.get('volumes', [])),
            'unexpected runtime identity or mounts',
        )
        # fsGroup gives the non-root init process access to its emptyDir only.
        require(sc.get('fsGroup', sc['runAsGroup']) == sc['runAsGroup'], 'unexpected group')
        sc['fsGroup'] = sc['runAsGroup']
        init = spec.setdefault('initContainers', [])
        previous = [v for v in init if v['name'] == 'install-release']
        # Updating the executable must preserve the relative position of
        # mounts added by later releases, e.g. academic role projections.
        binary_mount = dict(name='release-bin', mountPath=base, readOnly=True)
        if previous:
            require(
                len(previous) == 1
                and result['metadata'].get('annotations', {}).get('lab.example/binary-sha256')
                and c.get('command') == [base + '/app'],
                'previous release differs',
            )
            init.remove(previous[0])
            require(
                [v for v in c['volumeMounts'] if v['name'] == 'release-bin' or v['mountPath'] == base]
                == [binary_mount],
                'unexpected release mount',
            )
        else:
            require(
                not c.get('command')
                and not any(v['name'].startswith('release-') for v in spec.get('volumes', [])),
                'unexpected entrypoint or existing bundle',
            )
        parts = [dict(configMap=dict(name=self.key + '-%02d' % i)) for i in range(len(self.parts))]
        release_volumes = {
            'release-parts': dict(name='release-parts', projected=dict(defaultMode=0o444, sources=parts)),
            'release-bin': dict(name='release-bin', emptyDir=dict(sizeLimit='48Mi')),
        }
        volumes = spec.setdefault('volumes', [])
        if previous:
            # An unrelated mount may have been appended after these two. Keep
            # its position stable across upgrades and exact rollback checks.
            names = [v['name'] for v in volumes]
            require(all(names.count(n) == 1 for n in release_volumes), 'missing or repeated release volume')
            spec['volumes'] = [release_volumes.get(v['name'], v) for v in volumes]
        else:
            volumes.extend(release_volumes.values())
        init.append(
            dict(
                name='install-release',
                image=c['image'],
                imagePullPolicy='Never',
                command=['/bin/sh', '-ec', installer, 'install', self.packed, self.digest],
                securityContext=copy.deepcopy(c['securityContext']),
                resources=dict(
                    requests=dict(cpu='30m', memory='16Mi'), limits=dict(cpu='500m', memory='96Mi')
                ),
                volumeMounts=[
                    dict(name='release-parts', mountPath='/parts', readOnly=True),
                    dict(name='release-bin', mountPath='/out'),
                ],
            )
        )
        if not previous:
            c.setdefault('volumeMounts', []).append(binary_mount)
        c['command'] = [base + '/app']
        result['metadata'].setdefault('annotations', {})['lab.example/binary-sha256'] = self.digest
        return result

    def smoke(self, target, command):
        # No service labels, database credentials, live config or service tokens.
        source = target['spec']
        (app,) = source['containers']
        name = self.app + '-check-' + secrets.token_hex(5)
        spec = {k: source[k] for k in ('nodeSelector', 'tolerations', 'securityContext') if k in source}
        spec.update(
            automountServiceAccountToken=False,
            enableServiceLinks=False,
            restartPolicy='Never',
            volumes=[v for v in source['volumes'] if v['name'] in ('release-bin', 'release-parts')],
            initContainers=[i for i in source['initContainers'] if i['name'] == 'install-release'],
            containers=[
                dict(
                    name='test',
                    image=app['image'],
                    imagePullPolicy='Never',
                    command=command,
                    volumeMounts=[v for v in app['volumeMounts'] if v['name'] == 'release-bin'],
                    resources=app['resources'],
                    securityContext=app['securityContext'],
                )
            ],
            activeDeadlineSeconds=100,
            terminationGracePeriodSeconds=1,
        )
        metadata = dict(name=name, namespace=self.ns, labels=self.tags)
        pod = json.loads(
            k(
                'create',
                '-o',
                'json',
                '-f',
                '-',
                obj=dict(apiVersion='v1', kind='Pod', metadata=metadata, spec=spec),
            )
        )
        uid = pod['metadata']['uid']
        try:
            for _ in range(54):
                state = json.loads(k('-n', self.ns, 'get', 'pod', name, '-o', 'json'))
                require(state['metadata']['uid'] == uid, 'pod changed')
                if state['status']['phase'] in ('Succeeded', 'Failed'):
                    break
                time.sleep(2)
            if state['status']['phase'] != 'Succeeded':
                for kind in ['initContainerStatuses', 'containerStatuses']:
                    for row in state['status'].get(kind, []):
                        print(
                            row['name'],
                            list(row['state']),
                            row['state'].get('terminated', {}).get('exitCode'),
                        )
                raise RuntimeError('release smoke failed')
            print('PASS cold release reconstruction and execution', self.app, spec.get('nodeSelector'))
        finally:
            meta = json.loads(k('-n', self.ns, 'get', 'pod', name, '-o', 'json'))['metadata']
            require(
                uid == meta['uid'] and meta['labels']['lab.example/release'] == self.key, 'pod identity drift'
            )
            k('-n', self.ns, 'delete', 'pod', name, '--timeout=60s')


def current(ns, name):
    return json.loads(k('-n', ns, 'get', 'deployment', name, '-o', 'json'))['spec']['template']


def deploy(ns, name, before, after, check, dry=False, *, before_rollback=None):
    # The student worker imports only the artifact and client functions above.
    # Deployment mutations stay in the operator toolset.
    from deployment_rollout import Deployment

    Deployment(k, ns, name).deploy(before, after, check, dry=dry, before_rollback=before_rollback)

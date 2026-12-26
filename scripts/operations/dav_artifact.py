"""Reproducible offline DAV builds. Input is a reviewed Git commit, never the checkout."""

import copy
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_bundle import Release, installer, require, sha

ROOT = Path(__file__).resolve().parents[2]
LAYOUTS = Path('services/lab-runtime/internal/davrelease')
SOURCE = Path('deploy/coder-candidate/r50/cloud')


def build(revision, root=ROOT):
    require(re.fullmatch('[0-9a-f]{40}', revision), 'full DAV source commit required')
    archive = subprocess.check_output(['git', 'archive', revision, SOURCE], cwd=root, timeout=60)
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(archive)) as package:
            package.extractall(tmp, filter='data')
        target = Path(tmp) / 'dav'
        tool = root.parent / 'tools/go/bin/go'
        if not tool.is_file():
            tool = shutil.which('go')
        require(tool, 'Go toolchain required for an offline DAV build')
        subprocess.run(
            [
                tool,
                'build',
                '-trimpath',
                '-buildvcs=false',
                '-ldflags=-s -w',
                '-o',
                target,
                './cmd/exchange-dav',
            ],
            check=True,
            timeout=240,
            env=dict(
                os.environ,
                GOPROXY='off',
                GOTOOLCHAIN='local',
                CGO_ENABLED='0',
                GOWORK='off',
                GOENV='off',
                GOFLAGS='',
                GOOS='linux',
                GOARCH='amd64',
            ),
            cwd=Path(tmp) / SOURCE,
        )
        return target.read_bytes()


def with_parts(layout, pack):
    result = copy.deepcopy(layout)
    result.update(digest=pack.digest, packed=pack.packed)
    pod = result.get('pod')
    init = pod['initContainers'][0] if pod else result['init']
    volumes = pod['volumes'][2:] if pod else result['volumes']
    init['command'] = ['/bin/sh', '-ec', installer, 'install', pack.packed, pack.digest]
    volumes[0]['projected']['sources'] = [
        {'configMap': {'name': f'{pack.key}-{i:02d}'}} for i in range(len(pack.parts))
    ]
    return result


def checked_bundle(namespace, binary, layout):
    pack = Release(namespace, 'dav', binary, layout['digest'])
    require(layout == with_parts(layout, pack), 'DAV binary, installer or bundle drift')
    return pack


def packaged(namespace, layout, name):
    """Prefer the digest-checked executable from the installed operator release."""
    require(name in ('r79-dav', 'project-dav'), 'unexpected DAV package')
    file = ROOT / 'target' / name
    binary = file.read_bytes() if file.is_file() else build(layout['source'], ROOT)
    return checked_bundle(namespace, binary, layout)


def attach_home(original, binding, layout):
    claim, handle = binding
    result = copy.deepcopy(original)
    pod = result['template']['spec']
    app, = pod['containers']
    require(len(pod['volumes']) == len(app['volumeMounts']) == 3 and 'initContainers' not in pod
            and 'command' not in app and len(app['args']) == 8, 'unexpected base')
    pod['initContainers'] = [layout['init']]
    pod['volumes'].extend(layout['volumes'])
    pod['volumes'].append({'name': 'personal', 'persistentVolumeClaim': {'claimName': claim}})
    app['volumeMounts'].extend(layout['mounts'])
    app['command'] = layout['command']
    app['args'].append('--home-source=' + handle)
    return result


def without_home(current, binding, layout):
    result = copy.deepcopy(current)
    pod = result['template']['spec']
    app, = pod['containers']
    del pod['initContainers'], app['command'], pod['volumes'][3:], app['volumeMounts'][3:], app['args'][8:]
    require(attach_home(result, binding, layout) == current, 'unrecognized DAV release')
    return result


def render(revision):
    """Print a candidate manifest for review. Does not update any pin or contact a cluster."""
    layout = json.loads((ROOT / LAYOUTS / 'release.json').read_bytes())
    layout['source'] = revision
    binary = build(revision)
    pack = Release('local-check', 'dav', binary, sha(binary))
    layout = with_parts(layout, pack)
    image = json.loads((ROOT / SOURCE / 'examples/options.production.json').read_bytes())['image']
    return dict(
        source=revision, digest=pack.digest, packed=pack.packed, pod=project_template(layout, image)
    )


def project_template(layout, image):
    # One source for the Python publisher and the Go admission/controller.
    # Pin all defaults that affect the executable, probes or mount behaviour.
    def probe(path, interval):
        return dict(
            httpGet=dict(scheme='HTTPS', path=path, port=8443),
            periodSeconds=interval,
            timeoutSeconds=2,
            failureThreshold=3,
            successThreshold=1,
        )

    credentials = ('auth', 'tls')
    init = layout['init']
    app = dict(
        name='dav',
        image=image,
        imagePullPolicy='IfNotPresent',
        command=layout['command'],
        args=[
            '--listen=:8443',
            '--projects-only',
            '--data-dir=',
            '--auth-file=/run/exchange/auth/auth.json',
            '--tls-cert=/run/exchange/tls/tls.crt',
            '--tls-key=/run/exchange/tls/tls.key',
            '--expected-uid=@UID@',
            '--home-source=@HANDLE@',
        ],
        ports=[dict(name='https', containerPort=8443, protocol='TCP')],
        resources=init['resources'],
        securityContext=init['securityContext'],
        terminationMessagePath='/dev/termination-log',
        terminationMessagePolicy='File',
        livenessProbe=probe('/livez', 20),
        readinessProbe=probe('/readyz', 10),
        volumeMounts=[dict(name=k, mountPath='/run/exchange/' + k, readOnly=True) for k in credentials]
        + layout['mounts'],
    )
    volumes = [
        dict(name=k, secret=dict(secretName='exchange-dav-' + k + '-@SID@', defaultMode=420))
        for k in credentials
    ]
    volumes.extend(layout['volumes'])
    volumes.append(dict(name='personal', persistentVolumeClaim=dict(claimName='@CLAIM@')))
    return dict(
        automountServiceAccountToken=False,
        enableServiceLinks=False,
        securityContext=dict(
            runAsNonRoot=True,
            runAsUser='@UID@',
            runAsGroup='@UID@',
            fsGroup='@UID@',
            seccompProfile=dict(type='RuntimeDefault'),
        ),
        nodeSelector={'lab.example/role': 'compute'},
        dnsPolicy='ClusterFirst',
        restartPolicy='Always',
        schedulerName='default-scheduler',
        terminationGracePeriodSeconds=5,
        initContainers=[init],
        containers=[app],
        volumes=volumes,
    )


def project_spec(layout, *, sid, uid, claim, handle):
    require(
        re.fullmatch('[a-f0-9]{32}', sid)
        and re.fullmatch('home-[a-f0-9]{32}', claim)
        and re.fullmatch('pvc-[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}', handle)
        and type(uid) is int
        and 200000 <= uid <= 999999,
        'invalid Home binding',
    )
    template = json.dumps(layout['pod'])
    return json.loads(
        template.replace('"@UID@"', str(uid))
        .replace('@UID@', str(uid))
        .replace('@HANDLE@', handle)
        .replace('@CLAIM@', claim)
        .replace('@SID@', sid)
    )


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('revision')
    print(json.dumps(render(parser.parse_args().revision), indent=2))

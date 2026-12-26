"""Check personal disk delivery without touching Nextcloud or any user's files."""
from collections import Counter
import json
from pathlib import Path
import re

from . import check

MANIFEST = Path(__file__).resolve().parents[3] / 'services/lab-runtime/internal/davrelease/release.json'


def release(*, projects_only=False):
    manifest = MANIFEST.with_name('projects.json') if projects_only else MANIFEST
    spec = json.loads(manifest.read_bytes())
    return {key: spec[key] for key in ('source', 'digest')}


def observations(claims, rows, digest, modes=(), project_digest=None):
    home = {ns: name for ns, name, sc, phase in claims if sc == 'lab-home-longhorn' and phase == 'Bound'}
    expected = {(ns, 'exchange-dav-' + name.removeprefix('exchange-')) for ns, name, sc, phase in claims
                if sc == 'lab-exchange-longhorn' and phase == 'Bound' and name.startswith('exchange-')}
    active = Counter()
    stale = 0
    exclusive = set()
    offline = set()
    projects = set()
    for ns, binding, phase, mode, *view in modes:
        sid = view[0] if view else ''
        if mode == 'projects-only':
            if ns not in home or not re.fullmatch('[a-f0-9]{32}', sid) or phase not in ('', 'revoked'):
                stale += 1
                continue
            personal = (ns, 'exchange-dav-' + sid)
            projects.add(personal)
            expected.add(personal)
            if binding:
                mode = 'none'
            else:
                continue
        elif sid:
            stale += 1
        if not mode:
            continue  # Initial owners all have the two personal views.
        key = (ns, 'exchange-dav-'+binding)
        if mode == 'none' and phase in ('revoked','pending','ready'):
            # Before the first Cloud login or after revocation, keep checking
            # the claim and its backups without expecting a running service.
            if key in expected:
                offline.add(key)
        elif key not in expected or phase != 'ready' or mode not in ('exchange','projects'):
            stale += 1
        elif mode == 'exchange':
            exclusive.add(key)
    expected -= offline
    for ns, owner, deleting, desired, actual, ready, binary, claim in rows:
        # The controller validates old ReplicaSets too. Legacy exchange-only
        # history is supported, but an unknown Home build can delay accounting.
        target = project_digest if (ns, owner) in projects else digest
        correct = (target and binary == target and claim and claim == home.get(ns)
                   and re.fullmatch(r'coder-u-[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}', ns)
                   and claim == 'home-' + ns.removeprefix('coder-u-').replace('-', ''))
        if desired == '0':
            if deleting or actual != '0' or ready not in ('', '0') or ((claim or binary) and not correct):
                stale += 1
        elif (not deleting and desired == actual == ready == '1' and
              (not binary and not claim if (ns, owner) in exclusive else correct)):
            active[ns, owner] += 1
        else:
            stale += 1
    complete = bool(expected or offline) and active == Counter(expected) and not stale
    yield check('personal_files', '个人盘文件服务', complete,
                f'{len(expected)} 个网盘服务就绪，{len(offline)} 块盘无网盘入口',
                '核对实验盘、个人盘挂载和副本版本，检查是否有旧版本阻塞工作区额度释放')


def personal(kube):
    claims = kube.rows('pvc', ['.metadata.namespace', '.metadata.name', '.spec.storageClassName', '.status.phase'])
    pod = '.spec.template.spec'
    rows = kube.rows('replicasets', [
        '.metadata.namespace', '.metadata.ownerReferences[?(@.controller==true)].name',
        '.metadata.deletionTimestamp', '.spec.replicas', '.status.replicas', '.status.readyReplicas',
        pod + '.initContainers[?(@.name=="install-release")].command[-1]',
        pod + '.volumes[?(@.name=="personal")].persistentVolumeClaim.claimName',
    ], '-A', '-l', 'app=lab-exchange-dav')
    modes = kube.rows('namespaces', [
        '.metadata.name', r'.metadata.annotations.lab\.example/exchange-storage-id',
        r'.metadata.annotations.lab\.example/exchange-phase', r'.metadata.annotations.lab\.example/managed-cloud',
        r'.metadata.annotations.lab\.example/project-view-id',
    ], '-l', 'lab.example/managed-by=lab-runtime')
    pinned = release(projects_only=True)
    yield from observations(claims, rows, release()['digest'], modes, pinned['digest'])

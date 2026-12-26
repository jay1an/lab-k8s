"""Check personal disk delivery without touching Nextcloud or any user's files."""

from collections import Counter
import json
from pathlib import Path

from . import check, dav_runtime
from .dav import NS, SID

MANIFEST = Path(__file__).resolve().parents[3] / 'services/lab-runtime/internal/davrelease/release.json'


def manifest(*, projects_only=False):
    path = MANIFEST.with_name('projects.json') if projects_only else MANIFEST
    return json.loads(path.read_bytes())


def release(*, projects_only=False):
    spec = manifest(projects_only=projects_only)
    return {key: spec[key] for key in ('source', 'digest')}


def disks(claims):
    by_owner = {}
    for ns, name, kind, phase in claims:
        if not ns.startswith('coder-u-') or kind not in ('lab-home-longhorn', 'lab-exchange-longhorn'):
            continue
        key = ns, kind
        if not NS.fullmatch(ns) or key in by_owner or phase != 'Bound':
            raise ValueError('ambiguous or unavailable personal claim')
        if kind == 'lab-home-longhorn':
            if name != 'home-' + ns.removeprefix('coder-u-').replace('-', ''):
                raise ValueError('home owner mismatch')
        elif not name.startswith('exchange-') or not SID.fullmatch(name.removeprefix('exchange-')):
            raise ValueError('invalid experiment disk name')
        by_owner[key] = name
    return by_owner


def layouts(claims, modes, combined, projects):
    """Determine the exact live template for each enabled Cloud entry."""
    bound = disks(claims)
    expected = {}
    offline = 0
    seen = set()
    for ns, sid, phase, mode, project_id in modes:
        # Runtime also manages shared infrastructure such as GPU telemetry.
        if not ns.startswith('coder-u-') and not any((sid, phase, mode, project_id)):
            continue
        if not NS.fullmatch(ns) or ns in seen:
            raise ValueError('invalid or duplicate personal binding')
        seen.add(ns)
        home = bound.get((ns, 'lab-home-longhorn'))
        exchange = bound.pop((ns, 'lab-exchange-longhorn'), None)
        if exchange != ('exchange-' + sid if sid else None):
            raise ValueError('experiment binding mismatch')
        if bool(project_id) != (mode == 'projects-only'):
            raise ValueError('unexpected projects binding')
        if mode == 'projects-only':
            if (
                not SID.fullmatch(project_id)
                or project_id == sid
                or not home
                or phase != ('revoked' if sid else '')
            ):
                raise ValueError('invalid independent projects binding')
            expected[ns, 'exchange-dav-' + project_id] = (projects, home)
            offline += int(bool(exchange))
        elif not sid:
            if phase or mode not in ('', 'none'):
                raise ValueError('missing experiment identity')
        elif mode == 'none' and phase in ('revoked', 'pending', 'ready'):
            # Retain the disk before first Cloud login and after withdrawal.
            offline += 1
        elif phase == 'ready' and mode == 'exchange':
            expected[ns, 'exchange-dav-' + sid] = ('', '')
        elif phase == 'ready' and mode in ('', 'projects') and home:
            # Initial students predate the explicit managed-cloud annotation.
            expected[ns, 'exchange-dav-' + sid] = (combined, home)
        else:
            raise ValueError('inconsistent Cloud mode')
    if not seen:
        raise ValueError('missing student namespace observations')
    if any(kind == 'lab-exchange-longhorn' for _, kind in bound):
        raise ValueError('experiment disk has no matching namespace binding')
    return expected, offline


def replicas_match(rows, expected):
    active = Counter()
    for ns, owner, deleting, desired, actual, ready, binary, claim in rows:
        target = expected.get((ns, owner))
        if deleting or not target:
            return False
        if desired == '0':
            # An old exchange-only template has no installer or Home claim.
            if actual != '0' or ready not in ('', '0') or (binary, claim) not in (('', ''), target):
                return False
        elif desired == actual == ready == '1' and (binary, claim) == target:
            active[ns, owner] += 1
        else:
            return False
    return active == Counter(expected.keys())


def observations(claims, rows, digest, modes, project_digest):
    try:
        expected, offline = layouts(claims, modes, digest, project_digest)
    except ValueError:
        yield check(
            'personal_files',
            '个人盘文件服务',
            False,
            '',
            '核对账号开通状态、个人盘和实验盘的唯一绑定及撤权进度',
        )
        return
    complete = replicas_match(rows, expected)
    yield check(
        'personal_files',
        '个人盘文件服务',
        complete,
        f'{len(expected)} 个网盘服务就绪，{offline} 块盘无网盘入口',
        '核对实验盘、个人盘挂载和副本版本，检查是否有旧版本阻塞工作区额度释放',
    )


def personal(kube):
    claims = kube.rows(
        'pvc', ['.metadata.namespace', '.metadata.name', '.spec.storageClassName', '.status.phase']
    )
    pod = '.spec.template.spec'
    rows = kube.rows(
        'replicasets',
        [
            '.metadata.namespace',
            '.metadata.ownerReferences[?(@.controller==true)].name',
            '.metadata.deletionTimestamp',
            '.spec.replicas',
            '.status.replicas',
            '.status.readyReplicas',
            pod + '.initContainers[?(@.name=="install-release")].command[-1]',
            pod + '.volumes[?(@.name=="personal")].persistentVolumeClaim.claimName',
        ],
        '-A',
        '-l',
        'app=lab-exchange-dav',
    )
    modes = kube.rows(
        'namespaces',
        [
            '.metadata.name',
            r'.metadata.annotations.lab\.example/exchange-storage-id',
            r'.metadata.annotations.lab\.example/exchange-phase',
            r'.metadata.annotations.lab\.example/managed-cloud',
            r'.metadata.annotations.lab\.example/project-view-id',
        ],
        '-l',
        'lab.example/managed-by=lab-runtime',
    )
    combined = manifest()
    projects = manifest(projects_only=True)
    (report,) = observations(claims, rows, combined['digest'], modes, projects['digest'])
    if report.status != 'ok':
        yield report
        return
    yield check(
        report.key,
        report.label,
        dav_runtime.matches(kube, rows, combined, projects),
        report.detail,
        '核对在用网盘服务的就绪状态、镜像、安装程序和磁盘挂载，发布过程中请稍后再查',
    )

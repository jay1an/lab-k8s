"""Optional accounting for program copies, independent of users' disk quotas.

Read only namespace identities and server-side tables of managed ConfigMaps.
A revoked or stopped binding may still retain one or both release bundles.
"""

import re

from release_inventory import LIMIT_MIB, MIB, chunk_size, release_parts
from . import Result
from .dav import NS
from .personal import manifest


def students(kube):
    spaces = {}
    rows = kube.rows('namespaces', ['.metadata.name', '.metadata.uid'])
    if not rows:
        raise ValueError('missing namespace list')
    for name, uid in rows:
        if name.startswith('coder-u-'):
            if not NS.fullmatch(name) or name in spaces or not uid:
                raise ValueError('ambiguous student namespace')
            spaces[name] = uid
    return spaces


def bundle(projects_only):
    spec = manifest(projects_only=projects_only)
    if not re.fullmatch('[0-9a-f]{64}', spec['packed']):
        raise ValueError('invalid DAV program pin')
    key = 'dav-' + spec['packed'][:14]
    volumes = (spec['pod'] if projects_only else spec)['volumes']
    (volume,) = [v for v in volumes if v['name'] == 'release-parts']
    names = [source['configMap']['name'] for source in volume['projected']['sources']]
    if not names or names != [f'{key}-{i:02d}' for i in range(len(names))]:
        raise ValueError('invalid DAV program parts')
    return key, len(names)


def summary(kube, central):
    combined_key, combined_parts = bundle(False)
    projects_key, projects_parts = bundle(True)
    sizes = {combined_key: combined_parts, projects_key: projects_parts}
    if sizes[combined_key] != combined_parts:
        raise ValueError('conflicting DAV program pins')
    before = students(kube)
    copies = spaces = parts = other = incomplete = 0
    for namespace in sorted(before):
        groups = release_parts(kube.table, namespace, 'dav')
        spaces += bool(groups)
        copies += len(groups)
        for key, indices in groups.items():
            parts += len(indices)
            # For an older bundle the final index is unknown. Still count
            # every retained part and flag any observable gaps.
            other += key not in sizes
            expected = sizes.get(key, len(indices))
            incomplete += indices != set(range(expected))
    if before != students(kube):
        raise ValueError('student namespaces changed during inventory')

    total = (central.upper_bound + parts * chunk_size) / MIB
    detail = (
        f'{len(before)} 个空间中 {spaces} 个有副本，共 {copies} 组 {parts} 片，'
        f'个人部分上界 {parts * chunk_size / MIB:g} MiB，含中心共 {total:g} MiB。'
        f'当前每份上界为项目与实验盘 {combined_parts * chunk_size / MIB:g} MiB，'
        f'仅项目 {projects_parts * chunk_size / MIB:g} MiB'
    )
    if other:
        detail += f'。其中 {other} 组为非当前版本'
    if incomplete:
        detail += f'。{incomplete} 组分片不齐，请核对网盘服务'
    if total >= LIMIT_MIB:
        detail += f'。合计达到 {LIMIT_MIB} MiB 复核线，扩容前检查网络管理进程内存'
    status = 'warn' if incomplete or total >= LIMIT_MIB else 'ok'
    yield Result('control.student_cache', '个人网盘程序缓存', status, detail)

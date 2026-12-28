"""Service release metadata shared by diagnostics, staging and cache eviction.

Use kubectl's server table, never an all-namespace list of actual ConfigMaps.
The numbers are upper bounds on packed payload, not etcd usage or free space.
"""

from dataclasses import dataclass
import re

from portal_mounts import RELEASE as PORTAL_RELEASE
from release_bundle import Release, chunk_size

# Single-deployment services can be archived by release_cache after it checks
# all references. Collectors share a bundle across nodes and are measured only.
SERVICES = {'lab-policy': 'lab-policy', 'lab-runtime': 'lab-runtime-system', 'lab-resources': 'lab-resources'}
CENTRAL = {**SERVICES, 'collector': 'lab-gpu-telemetry'}
PORTAL = 'lab-portal-candidate'
MANAGED = 'app.kubernetes.io/managed-by=lab-release'
MIB = 1024**2

# Local release budget. The first 512 MiB network operator OOMs coincided
# with the cached services approaching 270 MiB by this measure. Do not use
# the much higher etcd database quota as a target for distributing binaries.
WARN_MIB = 160
LIMIT_MIB = 192


def names(run, namespace, *selection):
    rows = run('get', 'configmaps', '-n', namespace, *selection, '--no-headers', '--request-timeout=7s')
    for line in rows.splitlines():
        name, count, age = line.split()
        if not count.isdecimal() or not age:
            raise ValueError('unexpected ConfigMap table')
        yield name


def inventory(app, run):
    return release_parts(run, CENTRAL[app], app)


def release_parts(run, namespace, app):
    """One namespace at a time. Identical keys in other namespaces are distinct copies."""
    found = {}
    for name in names(run, namespace, '-l', MANAGED):
        match = re.fullmatch('(' + re.escape(app) + r'-[0-9a-f]{14})-([0-9]{2})', name)
        if not match:
            raise ValueError('unexpected managed release')
        indices = found.setdefault(match[1], set())
        index = int(match[2])
        if index in indices:
            raise ValueError('duplicate release part')
        indices.add(index)
    return found


@dataclass(frozen=True)
class Inventory:
    parts: dict[str, set[int]]
    portals: frozenset[str]

    @property
    def count(self):
        return sum(map(len, self.parts.values()))

    @property
    def upper_bound(self):
        return chunk_size * self.count + MIB * len(self.portals)

    @property
    def remaining(self):
        """Additional packed bytes permitted. Never block an existing version."""
        return max(0, LIMIT_MIB * MIB - self.upper_bound)

    def growth(self, key, size):
        if PORTAL_RELEASE.fullmatch(key):
            return 0 if key in self.portals else MIB
        app, _, suffix = key.rpartition('-')
        if app not in CENTRAL or not re.fullmatch(r'[a-f0-9]{14}', suffix) or size < 1:
            raise ValueError('unexpected service release')
        return len(set(range(size)) - self.parts.get(key, set())) * chunk_size


def inspect(run):
    parts = {}
    for app in CENTRAL:
        items = inventory(app, run)
        if not items:
            raise ValueError('missing cached service')
        parts.update(items)
    portals = frozenset(name for name in names(run, PORTAL) if PORTAL_RELEASE.fullmatch(name))
    if not portals:
        raise ValueError('missing portal releases')
    return Inventory(parts, portals)


def check_growth(run, key, size=1):
    """No implicit deletion. A verification or existing immutable entry needs no new space."""
    current = inspect(run)
    growth = current.growth(key, size)
    projected = (current.upper_bound + growth) / MIB
    if growth > current.remaining:
        raise RuntimeError(
            f'发布缓存预计上界 {projected:g} MiB，超过总上限 {LIMIT_MIB} MiB。'
            f'本次需新增 {growth / MIB:g} MiB，目前可新增 {current.remaining / MIB:g} MiB。'
            '先核对 labctl control 和 release_cache.py'
        )
    print(f'发布缓存预计上界 {projected:g} MiB，新增至多 {growth / MIB:g} MiB')


def install_program(run, bundle: Release, *, dry: bool):
    """Apply the same budget to releases, rollbacks and offline restores.

    Call under the publication lock. An already installed version has zero
    growth even above the budget. Per-student DAV bundles never use this path.
    """
    if CENTRAL.get(bundle.app) != bundle.ns or not bundle.key.startswith(bundle.app + '-'):
        raise ValueError('unexpected central service or namespace')
    check_growth(run, bundle.key, len(bundle.parts))
    bundle.install(dry=dry)

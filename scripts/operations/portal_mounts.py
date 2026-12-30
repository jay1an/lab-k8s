"""Plan an offline portal release without changing the running cluster.

The entry page and manifest always point to the same immutable ConfigMap.
Every asset in an old HTML file must stay reachable, even after a rollback.
A single projected volume contains the explicitly selected hashed files.
"""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
import re

ROOT = '/usr/share/nginx/html/'
ENTRY = ('index.html', 'build-metadata.json')
ASSETS = 'portal-assets'
PREFIX = 'gz-'
SERVER = 'portal-compression'
SERVER_PATH = '/etc/nginx/nginx.conf'
SERVER_DIGEST = '004033b195b9840ffc030d7741cfa563839701525d32cacad71fabba310a79c8'
SERVER_MAP = SERVER + '-' + SERVER_DIGEST[:12]
RELEASE = re.compile(r'portal-r[0-9]+[a-z]?-[0-9a-f]{12}')
FILENAME = re.compile(r'[a-zA-Z0-9_]+-[\w-]{8,32}\.(?:js|css)', flags=re.ASCII)


@dataclass(frozen=True)
class Layout:
    active: str
    assets: dict[str, str]  # filename -> logical release
    compressed: frozenset[str] = frozenset()

    def source(self, label):
        return PREFIX + label if label in self.compressed else label

    @property
    def releases(self):
        return frozenset(self.assets.values()) | {self.active}

    def switch(self, active, assets):
        # New releases follow the current storage format. Do not silently
        # reinterpret an interrupted compression migration.
        expect(not self.compressed or self.compressed == self.releases, 'finish or reverse portal compression')
        return Layout(active, assets, frozenset(assets.values()) | {active} if self.compressed else frozenset())


def is_map(name):
    return bool(RELEASE.fullmatch(name.removeprefix(PREFIX)) or
                re.fullmatch(SERVER + '-[0-9a-f]{12}', name))


def server_mount():
    return dict(name=SERVER, mountPath=SERVER_PATH, subPath='nginx.conf', readOnly=True)


def server_volume():
    return dict(name=SERVER, configMap=dict(name=SERVER_MAP, defaultMode=420))


def expect(test, why):
    if not test:
        raise ValueError(why)


def layout(template):
    """Validate and read the legacy per-file mounts or the compact layout."""
    spec = template['spec']
    container, = spec['containers']
    mounts = container['volumeMounts']
    volumes = {v['name']: v for v in spec['volumes']}
    expect(len(volumes) == len(spec['volumes']), 'duplicate volume')
    used = set()
    pages = {}
    assets = {}
    encodings = {}

    def source(name):
        label = name.removeprefix(PREFIX)
        compressed = label != name
        expect(RELEASE.fullmatch(label) and encodings.setdefault(label, compressed) == compressed,
               'invalid or conflicting release sources')
        return label

    def asset(key, origin):
        expect(RELEASE.fullmatch(origin) and FILENAME.fullmatch(key), 'unexpected asset origin or filename')
        expect(key not in assets, 'duplicate asset ' + key)
        assets[key] = origin

    for mount in mounts:
        name = mount['name']
        path = mount['mountPath']
        if name == SERVER or path == SERVER_PATH:
            expect(name not in used and mount == server_mount() and volumes[name] == server_volume(),
                   'unexpected gzip configuration')
            used.add(name)
            continue
        if not path.startswith(ROOT):
            expect(not RELEASE.fullmatch(name) and name != ASSETS, 'unexpected release mount')
            continue
        used.add(name)
        key = path.removeprefix(ROOT)
        volume = volumes[name]
        expect(mount.get('readOnly'), 'writable web root mount')
        if key == 'identity-config.json':
            expect(name == 'portal-identity' and mount.get('subPath') == key, 'unexpected identity mount')
        elif key == 'assets':
            expect(name == ASSETS and 'subPath' not in mount, 'unexpected asset directory')
            for item in volume['projected']['sources']:
                ref = item['configMap']
                expect(not ref.get('optional') and ref['items'], 'missing release files')
                label = source(ref['name'])
                suffix = '.gz' if encodings[label] else ''
                for row in ref['items']:
                    expect(row['key'] + suffix == row['path'], 'unexpected asset alias')
                    asset(row['key'], label)
        else:
            expect(source(volume['configMap']['name']) == name and not volume['configMap'].get('optional'),
                   'unexpected page source')
            if key in ENTRY:
                expect(key not in pages and mount.get('subPath') == key, 'duplicate or aliased page')
                pages[key] = name
            else:
                expect(key.startswith('assets/') and mount.get('subPath') == key[7:], 'unexpected web file')
                asset(key[7:], name)

    expect('portal-identity' in used and len(pages) == 2 and len(set(pages.values())) == 1,
           'missing identity or mixed portal entries')
    expect(assets and not any(n not in used and (RELEASE.fullmatch(n) or n == ASSETS) for n in volumes),
           'empty assets or unrelated release volume')
    packed = frozenset(label for label, compressed in encodings.items() if compressed)
    expect(bool(packed) == (SERVER in used) == (SERVER in volumes), 'incomplete gzip configuration')
    return Layout(pages[ENTRY[0]], assets, packed)


def compose(template, active, files, *, compressed=None):
    """Keep unrelated volume and container settings identical between steps."""
    expect(RELEASE.fullmatch(active), 'unexpected entry source')
    original = layout(template)
    expect(original.assets.items() <= files.items(), 'refusing to drop or replace a cached asset')
    target = (original.switch(active, files) if compressed is None
              else Layout(active, files, frozenset(compressed)))
    expect(target.compressed <= target.releases, 'unknown compressed source')
    groups = defaultdict(list)
    for filename, origin in sorted(files.items()):
        expect(RELEASE.fullmatch(origin) and FILENAME.fullmatch(filename), 'invalid asset mapping')
        path = filename + ('.gz' if origin in target.compressed else '')
        groups[target.source(origin)].append(dict(key=filename, path=path))

    plan = deepcopy(template)
    spec = plan['spec']
    container, = spec['containers']

    def unrelated(item):
        return item['name'] not in (ASSETS, SERVER) and not RELEASE.fullmatch(item['name'])

    spec['volumes'] = [v for v in spec['volumes'] if unrelated(v)] + [
        dict(name=active, configMap=dict(name=target.source(active), defaultMode=420)),
        dict(name=ASSETS, projected=dict(defaultMode=420, sources=[
            dict(configMap=dict(name=source, items=items)) for source, items in sorted(groups.items())
        ])),
    ]
    container['volumeMounts'] = [m for m in container['volumeMounts'] if unrelated(m)] + [
        dict(name=active, mountPath=ROOT + key, subPath=key, readOnly=True) for key in ENTRY
    ] + [dict(name=ASSETS, mountPath=ROOT + 'assets', readOnly=True)]
    if target.compressed:
        spec['volumes'].append(server_volume())
        container['volumeMounts'].append(server_mount())
    pre_stop = dict(preStop=dict(sleep=dict(seconds=5)))
    expect(container.setdefault('lifecycle', pre_stop) == pre_stop, 'unexpected portal lifecycle')
    expect(layout(plan) == target, 'incomplete portal plan')
    return plan

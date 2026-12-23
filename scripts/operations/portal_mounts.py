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
RELEASE = re.compile(r'portal-r[0-9]+[a-z]?-[0-9a-f]{12}')
FILENAME = re.compile(r'[a-zA-Z0-9_]+-[\w-]{8,32}\.(?:js|css)', flags=re.ASCII)


@dataclass(frozen=True)
class Layout:
    active: str
    assets: dict[str, str]  # filename -> immutable ConfigMap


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

    def asset(key, origin):
        expect(RELEASE.fullmatch(origin) and FILENAME.fullmatch(key), 'unexpected asset origin or filename')
        expect(key not in assets, 'duplicate asset ' + key)
        assets[key] = origin

    for mount in mounts:
        name = mount['name']
        path = mount['mountPath']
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
                source = item['configMap']
                expect(not source.get('optional') and source['items'], 'missing release files')
                for row in source['items']:
                    expect(row['key'] == row['path'], 'unexpected asset alias')
                    asset(row['key'], source['name'])
        else:
            expect(RELEASE.fullmatch(name) and volume['configMap']['name'] == name, 'unexpected page source')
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
    return Layout(pages[ENTRY[0]], assets)


def compose(template, active, files):
    """Keep unrelated volume and container settings identical between steps."""
    expect(RELEASE.fullmatch(active), 'unexpected entry source')
    original = layout(template)
    expect(original.assets.items() <= files.items(), 'refusing to drop or replace a cached asset')
    groups = defaultdict(list)
    for filename, origin in sorted(files.items()):
        expect(RELEASE.fullmatch(origin) and FILENAME.fullmatch(filename), 'invalid asset mapping')
        groups[origin].append(dict(key=filename, path=filename))

    plan = deepcopy(template)
    spec = plan['spec']
    container, = spec['containers']

    def unrelated(item):
        return item['name'] != ASSETS and not RELEASE.fullmatch(item['name'])

    spec['volumes'] = [v for v in spec['volumes'] if unrelated(v)] + [
        dict(name=active, configMap=dict(name=active, defaultMode=420)),
        dict(name=ASSETS, projected=dict(defaultMode=420, sources=[
            dict(configMap=dict(name=source, items=items)) for source, items in sorted(groups.items())
        ])),
    ]
    container['volumeMounts'] = [m for m in container['volumeMounts'] if unrelated(m)] + [
        dict(name=active, mountPath=ROOT + key, subPath=key, readOnly=True) for key in ENTRY
    ] + [dict(name=ASSETS, mountPath=ROOT + 'assets', readOnly=True)]
    pre_stop = dict(preStop=dict(sleep=dict(seconds=5)))
    expect(container.setdefault('lifecycle', pre_stop) == pre_stop, 'unexpected portal lifecycle')
    expect(layout(plan) == Layout(active, files), 'incomplete portal plan')
    return plan

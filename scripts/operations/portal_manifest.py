"""Verify the complete set of portal files without duplicating shared chunks.

Each release owns its entry page, manifest and new assets. The projected
volume supplies files already served by older releases. Validate both the
old self-contained ConfigMaps and the new incremental ones before staging.
"""

import json

from portal_mounts import ENTRY, FILENAME, RELEASE
from release_bundle import require, sha

HTML, METADATA = ENTRY

# These three deployments used JS digests as names. Pin their complete
# manifests here so every other release can require a manifest-based name.
LEGACY_MANIFESTS = {
    'portal-r46-319022a024c5': '931dd3bd4403b0c3a06066d079ce7690ca0fec71ddedb2b07c93f5daaa4a4976',
    'portal-r47-c26e752186b3': '541cf1be456ec37c8f692ca4ae68d725969f27fb865075d5fdc89b5c0be68048',
    'portal-r55-378054f3f298': 'd8ee57ce9009f35eabb03f404e5a024258d617f278189fb30ed30b4e076fa2ff',
}


def contribution(current, bundles, label, files):
    """Assign each hashed filename once and reject collisions before a write."""
    assets = current.copy()
    added = {key: files[key] for key in ENTRY}
    for name in files.keys() - set(ENTRY):
        origin = assets.setdefault(name, label)
        if origin == label:
            added[name] = files[name]
        else:
            require(bundles[origin].get(name) == files[name], 'asset name collision ' + name)
    return assets, added


def _entries(label, manifest):
    digest = sha(manifest.encode())
    expected = LEGACY_MANIFESTS.get(label)
    matches = digest == expected if expected else label.endswith('-' + digest[:12])
    require(RELEASE.fullmatch(label) and matches, 'portal manifest drift ' + label)
    entries = json.loads(manifest)['files']
    seen = set()
    for entry in entries:
        path = entry['path']
        name = path.removeprefix('assets/')
        require(
            (path == HTML or (path.startswith('assets/') and FILENAME.fullmatch(name))) and name not in seen,
            'invalid or duplicate manifest path ' + label,
        )
        seen.add(name)
        yield name, entry
    require(HTML in seen, 'missing portal entry in manifest ' + label)


def verify_catalog(assets, bundles):
    """Check every selected source and every manifest, even for rollback-only files."""
    sources = {}
    for name, owner in assets.items():
        require(FILENAME.fullmatch(name) and name in bundles.get(owner, {}), 'missing portal asset ' + name)
        sources[name] = bundles[owner][name]

    for label, contents in bundles.items():
        require(set(ENTRY) <= contents.keys(), 'missing portal entry ' + label)
        declared = {METADATA}
        for name, entry in _entries(label, contents[METADATA]):
            declared.add(name)
            text = contents[HTML] if name == HTML else sources.get(name)
            require(
                isinstance(text, str) and contents.get(name, text) == text,
                'missing or conflicting asset ' + label + '/' + name,
            )
            data = text.encode()
            require(
                type(entry['bytes']) is int and len(data) == entry['bytes'] and sha(data) == entry['sha256'],
                'portal file drift ' + label + '/' + name,
            )
        require(contents.keys() <= declared, 'undeclared portal files ' + label)

"""Offline publication with a reversible entry switch.

Stage the union of all hashed assets, verify through the gateway, then switch
the HTML and its manifest together. Both steps use compare-and-swap rollout
with automatic restoration on failure. Old tabs retain their exact files.
"""
import json
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_inventory import PORTAL as NS, check_growth
from portal_manifest import contribution, verify_catalog
import portal_encoding
from portal_mounts import ENTRY, FILENAME, PREFIX, SERVER_MAP, compose, layout
from release_bundle import current, deploy, k, require, sha

IMAGE = 'localhost/lab-portal@sha256:4fb5a70c19487a77303c7d109ef765eac18b6a933f066c3983bd7b84e05cdf25'
PORTAL = 'https://coder.lab.apple1ab.site/lab/'
HTML, METADATA = ENTRY


def build(folder, revision, expected):
    """Check every referenced byte. Source maps remain local."""
    meta = json.loads((folder / METADATA).read_bytes())
    config = dict(base='/lab/', api_base='/api/v2/lab/platform',
                  coder_access_url='https://coder.lab.apple1ab.site',
                  coder_app_hostname='*.apps.lab.apple1ab.site')
    require(re.fullmatch('[0-9a-f]{40}', revision) and meta['source_ref'] == revision
            and meta['product'] == 'lab-portal' and meta['git_available'] is True and meta['source_verified'] is True
            and meta['dirty'] is False and meta['fixture_allowed'] is False
            and meta['environment'] == 'production' and meta['config'] == config, 'unverified portal build')
    meta['files'] = [entry for entry in meta['files'] if not entry['path'].endswith('.map')]
    files = {METADATA: json.dumps(meta, indent=2) + '\n'}
    for entry in meta['files']:
        path = entry['path']
        require(path not in files and (path == HTML or (
            path.startswith('assets/') and FILENAME.fullmatch(path[7:]))), 'unexpected file')
        content = (folder / path).read_bytes()
        require(len(content) == entry['bytes'] and sha(content) == entry['sha256'], 'build changed')
        files[path] = content.decode()
    index, = [p for p in files if p.startswith('assets/index-') and p.endswith('.js')]
    css, = [p for p in files if p.endswith('.css')]
    scripts = [p for p in files if p.endswith('.js')]
    if expected.startswith('manifest:'):
        require(expected == 'manifest:' + sha(files[METADATA].encode()), 'manifest changed')
    else:
        # Earlier releases pinned the only JS file.
        require(len(files) == 4 and sha(files[index].encode()) == expected, 'unexpected legacy script')
    # Permit only the four literal navigation targets, never paper API paths.
    paper_links = re.compile(r"""(["'])/apps/lab_papers/(?:\?view=(?:mine|review|students))?\1""")
    require(all('/lab/' + name in files[HTML] for name in (index, css))
            and all('lab_papers' not in paper_links.sub('', files[name]) for name in scripts)
            and 'https://cloud.lab.apple1ab.site/' in files[index], 'portal content mismatch')
    return files


def fetch(path, *, compressed=False):
    return subprocess.check_output([
        'curl', '--noproxy', '*', '--max-time', '12', '--retry', '4', '--retry-delay', '1',
        '--retry-max-time', '15', '--fail', '--silent', '--show-error',
        '--header', 'Cache-Control: no-cache',
        '--header', 'Accept-Encoding: ' + ('gzip' if compressed else 'identity'),
        PORTAL + ('' if path == HTML else path),
    ])


def archive(label, data=None, *, dry=False, reserved=()):
    """Read the exact immutable version. Creation is allowed only for a supplied build."""
    saved = k('-n', NS, 'get', 'cm', label, '--ignore-not-found', '-o', 'json')
    # A prior publication may have stopped before mounting a complete
    # legacy release. The caller checks any additional files in full.
    existing = bool(saved)
    if not existing:
        require(data is not None, 'missing previous bundle ' + label)
        if label not in reserved:
            check_growth(k, label)
        body = dict(apiVersion='v1', kind='ConfigMap', metadata=dict(name=label, namespace=NS),
                    immutable=True, **portal_encoding.encode(label, data))
        saved = k('create', '--dry-run=' + ('server' if dry else 'none'),
                  '-f', '-', '-o', 'json', obj=body)
    content = portal_encoding.decode(json.loads(saved), NS, label)
    if data is not None:
        require(content == data or (existing and data.items() <= content.items()), 'config map drift')
    return content


def template():
    before = current(NS, NS)
    spec = before['spec']
    container, = spec['containers']
    require(container['name'] == 'portal' and container['image'] == IMAGE
            and spec.get('automountServiceAccountToken') is False, 'unexpected portal identity')
    return before


def verify_files(plan, bundles):
    """Only check HTTP once all old gateway connections have drained."""
    for _ in range(30):
        pods = json.loads(k('-n', NS, 'get', 'pods', '-l', 'app.kubernetes.io/name=' + NS, '-o', 'json'))['items']
        if pods and all(not p['metadata'].get('deletionTimestamp') and layout(p) == plan for p in pods):
            break
        time.sleep(1)
    else:
        raise RuntimeError('portal drain incomplete')
    for page in ENTRY:
        require(fetch(page) == bundles[plan.active][page].encode(), 'live entry mismatch ' + page)
    for filename, origin in plan.assets.items():
        require(fetch('assets/' + filename) == bundles[origin][filename].encode(), 'asset mismatch ' + filename)
    print('PASS served entry and', len(plan.assets), 'hashed assets', plan.active)


def publish(folder, revision, digest, series, prior, check, mode):
    require(mode in ('--check', '--release', '--verify', '--rollback', '--check-rollback')
            and re.fullmatch('r[0-9]+[a-z]?', series), 'unknown mode')
    files = build(folder, revision, digest)
    data = {Path(name).name: content for name, content in files.items()}
    label = 'portal-' + series + '-' + sha(data[METADATA].encode())[:12]
    before = template()
    start = layout(before)
    require(start.active in {label, prior}, 'unexpected active release')
    dry = mode in ('--check', '--check-rollback')
    rollback = mode in ('--rollback', '--check-rollback')
    target = prior if rollback else label
    require(mode != '--verify' or start.active == label, 'not deployed')
    require(not rollback or start.active == label, 'rollback requires current release')

    packed = bool(start.compressed)
    if packed:
        require(start.compressed == start.releases, 'finish portal compression before a release')
        archive(SERVER_MAP)
    prefix = PREFIX if packed else ''
    bundles = {origin: archive(prefix + origin) for origin in start.releases | {prior}}
    assets, added = contribution(start.assets, bundles, label, data)
    # A retry may find an existing complete release, a staged incremental
    # one or an entry-only release. Every manifest must still reconstruct.
    if label in bundles:
        require(added.items() <= bundles[label].items(), 'published build drift')
    else:
        require(mode in ('--release', '--check'), 'missing release')
        require(len(json.dumps(added, ensure_ascii=False).encode()) < 970000, 'portal contribution too large')
    verify_catalog(assets, {label: added, **bundles})
    if label not in bundles:
        bundles[label] = archive(prefix + label, added, dry=dry)
        if bundles[label] != added:
            verify_catalog(assets, bundles)
    new_bytes = sum(len(text.encode()) for text in added.values())
    reused = sum(len(text.encode()) for text in data.values()) - new_bytes
    print('PASS portal manifests', len(bundles), 'release bytes', new_bytes, 'reused bytes', reused)
    staged = start.switch(start.active, assets)
    final = start.switch(target, assets)

    def verify():
        require(layout(template()) == final, 'unexpected portal configuration')
        verify_files(final, bundles)
        check()

    if start.active == target:
        return verify()
    verify_files(start, bundles)
    stage = compose(before, start.active, assets)
    after = compose(stage, target, assets)

    def verify_stage():
        verify_files(staged, bundles)

    if before != stage:
        deploy(NS, NS, before, stage, verify_stage, dry=True)
    deploy(NS, NS, before, after, verify, dry=True)
    if dry:
        return
    if before != stage:
        deploy(NS, NS, before, stage, verify_stage)
        require(template() == stage, 'unexpected stage change')
    deploy(NS, NS, stage, after, verify)

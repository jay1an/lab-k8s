"""Release verified workspace templates without rebuilding any existing workspace.

Only the previous and candidate pairs are included in the new catalog. Keep
the original immutable catalog intact. A template rollback uses the same
catalog since it already includes both known-good R58 versions.
"""
import argparse
from contextlib import ExitStack
import copy
import fcntl
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workspaces as ws
from versions import PREVIOUS_CATALOG, TEMPLATES
from backend import DIRECTORY, STATES, bindings, both, k, policy, preflight, read, require, step, svc, verify_api


def catalog():
    current = read('configmap', PREVIOUS_CATALOG, '-n', policy)
    raw = current['data']['images.json']
    require(current['immutable'] and 'workspace-images-' + ws.bundle.digest(raw.encode())[:12] == PREVIOUS_CATALOG,
            'unexpected prior catalog content')
    doc = json.loads(raw)
    rows = [t for t in doc['templates'] if t['template_version_id'] == svc.versions[t['template_slug']]]
    require(doc['version'] == 1 and len(rows) == len(TEMPLATES) and {t['template_slug'] for t in rows} == set(TEMPLATES),
            'catalog missing active template')
    new = [dict(t, template_version_id=TEMPLATES[t['template_slug']]) for t in rows]
    value = json.dumps(dict(version=1, templates=rows + new), sort_keys=True)
    name = 'workspace-images-' + ws.bundle.digest(value.encode())[:12]
    return dict(apiVersion='v1', kind='ConfigMap', metadata=dict(name=name, namespace=policy),
                immutable=True, data={'images.json': value})


def ensure_catalog(doc, action):
    name = doc['metadata']['name']
    result = k('get', 'configmap', name, '-n', policy, '--ignore-not-found', '-o', 'json')
    if not result:
        require(action in ('check', 'prepare'), 'prepare the catalog first')
        result = k('create', '--dry-run=' + ('server' if action == 'check' else 'none'), '-o', 'json', '-f', '-', obj=doc)
    live = json.loads(result)
    require(live['immutable'] and live['data'] == doc['data'] and not live.get('binaryData'), 'catalog drift')
    return name


def register_versions(doc, *, verify_only):
    rows = [row for row in json.loads(doc['data']['images.json'])['templates']
            if row['template_version_id'] == TEMPLATES[row['template_slug']]]
    entries = [item for row in rows for item in row['environments']]
    refs = svc.pin.catalog.refs
    require(len(rows) == 2 and len(entries) == 3 and {item['environment'] for item in entries} == set(refs),
            'unexpected candidate environments')
    for item in entries:
        require(refs[item['environment']].endswith('@' + item['image_digest']), 'image digest mismatch')
    svc.pin.catalog.register(dict(version=1, templates=rows), 'r71', verify_only=verify_only)


def prepare(before, name, dry, verify):
    updated = copy.deepcopy(before)
    container, = updated['spec']['containers']
    vol, = [v for v in updated['spec']['volumes'] if v['name'].startswith('workspace-images-')]
    mount, = [m for m in container['volumeMounts'] if m['mountPath'] == '/etc/lab-images']
    require(vol['name'] == mount['name'] == vol['configMap']['name'] and mount['readOnly'], 'unexpected catalog mount')
    if vol['name'] == name:
        return
    require(vol['name'] == PREVIOUS_CATALOG, 'unrecognized catalog')
    mount['name'] = vol['name'] = vol['configMap']['name'] = name
    svc.deploy(policy, policy, before, updated, verify, dry=True)
    if not dry:
        svc.deploy(policy, policy, before, updated, verify)


def running():
    """Record only identities and restart counts, never workload arguments."""
    result = {}
    for pod in read('pods', '-A', '-l', 'app=coder-workspace')['items']:
        meta = pod['metadata']
        result[meta['uid']] = [c['restartCount'] for c in pod['status'].get('containerStatuses', [])]
    return result


def promote(rollback, verify):
    before, target = (TEMPLATES, svc.versions) if rollback else (svc.versions, TEMPLATES)
    if ws.active() == target:
        return verify(target)
    require(ws.active() == before, 'template change in progress')
    inputs = dict(body=ws.archive, marker=ws.marker, old=ws.source_versions())
    with ws.previous.maintenance() as admin:
        ws.previous.r.promote(admin, rollback, **inputs)
        try:
            verify(target)
        except BaseException:
            ws.previous.r.promote(admin, not rollback, **inputs)
            verify(before)
            raise


def run(action):
    baseline = preflight()
    before = both()
    state = STATES[step(before)]
    require(state.api == STATES['student-api'].api, 'unknown backend release')
    require(ws.versions() == TEMPLATES, 'candidate version changed')
    require(not (state.enrollment and action == 'rollback'), 'disable new enrollments first')
    for name in TEMPLATES:
        ws.archive(name)
    for env in ws.trial.choices:
        ws.check_receipt(env)
    existing = running()
    document = catalog()
    name = ensure_catalog(document, action)

    def check(expected):
        require(ws.active() == expected, 'Coder version changed')
        svc.gateway_ready(state.api.digest)
        svc.pin.verify(expected)
        verify_api(state)
        require(baseline == bindings(), 'claims or budgets changed')
        require(existing == running(), 'workspace activity changed, check before proceeding')
        print('PASS catalog, API, access and stable workspace pods', len(existing))

    if action in ('check', 'prepare'):
        require(ws.active() == svc.versions, 'prepare requires current R58 templates')
        if action == 'prepare':
            register_versions(document, verify_only=False)
            register_versions(document, verify_only=True)
        prepare(before[policy], name, action == 'check', lambda: check(svc.versions))
    else:
        require(any(v['name'] == name and v['configMap']['name'] == name for v in before[policy]['spec']['volumes']),
                'catalog not mounted')
        if action != 'rollback':
            register_versions(document, verify_only=True)
        if action == 'verify':
            check(TEMPLATES)
        else:
            promote(action == 'rollback', check)
    print('PASS', action, name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'prepare', 'release', 'verify', 'rollback'))
    args = parser.parse_args()
    os.umask(0o077)
    with ExitStack() as stack:
        for path in [DIRECTORY / 'backend.lock', svc.build.target / 'trial.lock']:
            handle = stack.enter_context(path.open('a'))
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(args.action)

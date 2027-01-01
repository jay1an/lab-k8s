"""Release verified workspace templates without rebuilding any existing workspace.

Only the previous and candidate pairs are included in the new catalog. Keep
the original immutable catalog intact. A template rollback uses the same
catalog since it already includes the two prior active versions.
"""
import argparse
import copy
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
from types import ModuleType

OPS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(OPS / 'r71'), str(OPS)]
import workspaces as ws
from maintenance_lock import maintenance
from r71.rollout_tools import services, templates, TRIAL_ENVIRONMENTS
from r71.versions import (PREVIOUS_CATALOG, R71_CATALOG, R71_TEMPLATES, R73_CATALOG, R73_TEMPLATES,
                      R79_CATALOG, R79_TEMPLATES)
from r71.account_checks import verify_api
from r71.cluster_checks import bindings, preflight, read
from r71.service_state import both, policy, step
from r71.versions import STATES
from r71.rollout_tools import DIRECTORY
from release_bundle import k, require


@dataclass(frozen=True)
class Release:
    series: str
    tools: ModuleType
    catalog: str
    expected_catalog: str
    previous: dict
    target: dict


def release_plan(series):
    if series == 'r71':
        return Release(series, ws, PREVIOUS_CATALOG, R71_CATALOG, services().versions, R71_TEMPLATES)
    if series == 'r73':
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'r73'))
        import status_templates
        return Release(series, status_templates, R71_CATALOG, R73_CATALOG, R71_TEMPLATES, R73_TEMPLATES)
    if series == 'r79':
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'r79'))
        import account_templates
        return Release(series, account_templates, R73_CATALOG, R79_CATALOG, R73_TEMPLATES, R79_TEMPLATES)
    raise ValueError('unrecognized workspace release')


def catalog(release):
    current = read('configmap', release.catalog, '-n', policy)
    raw = current['data']['images.json']
    require(current['immutable'] and 'workspace-images-' + ws.bundle.digest(raw.encode())[:12] == release.catalog,
            'unexpected prior catalog content')
    doc = json.loads(raw)
    rows = [t for t in doc['templates'] if t['template_version_id'] == release.previous[t['template_slug']]]
    require(doc['version'] == 1 and len(rows) == len(release.target) and {t['template_slug'] for t in rows} == set(release.target),
            'catalog missing active template')
    new = [dict(t, template_version_id=release.target[t['template_slug']]) for t in rows]
    value = json.dumps(dict(version=1, templates=rows + new), sort_keys=True)
    name = 'workspace-images-' + ws.bundle.digest(value.encode())[:12]
    require(name == release.expected_catalog, 'candidate catalog digest mismatch')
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


def register_versions(release, doc, *, verify_only):
    rows = [row for row in json.loads(doc['data']['images.json'])['templates']
            if row['template_version_id'] == release.target[row['template_slug']]]
    entries = [item for row in rows for item in row['environments']]
    svc = services()
    refs = svc.pin.catalog.refs
    require(len(rows) == 2 and len(entries) == 3 and {item['environment'] for item in entries} == set(refs),
            'unexpected candidate environments')
    for item in entries:
        require(refs[item['environment']].endswith('@' + item['image_digest']), 'image digest mismatch')
    svc.pin.catalog.register(dict(version=1, templates=rows), release.series, verify_only=verify_only)


def prepare(release, before, name, dry, verify):
    updated = copy.deepcopy(before)
    container, = updated['spec']['containers']
    vol, = [v for v in updated['spec']['volumes'] if v['name'].startswith('workspace-images-')]
    mount, = [m for m in container['volumeMounts'] if m['mountPath'] == '/etc/lab-images']
    require(vol['name'] == mount['name'] == vol['configMap']['name'] and mount['readOnly'], 'unexpected catalog mount')
    if vol['name'] == name:
        return
    require(vol['name'] == release.catalog, 'unrecognized catalog')
    mount['name'] = vol['name'] = vol['configMap']['name'] = name
    svc = services()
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


def promote(release, rollback, verify):
    before, target = (release.target, release.previous) if rollback else (release.previous, release.target)
    if ws.active() == target:
        return verify(target)
    require(ws.active() == before, 'template change in progress')
    tools = release.tools
    inputs = dict(body=tools.archive, marker=tools.marker, old=tools.source_versions())
    previous = templates()
    with previous.maintenance() as admin:
        previous.r.promote(admin, rollback, **inputs)
        try:
            verify(target)
        except BaseException:
            previous.r.promote(admin, not rollback, **inputs)
            verify(before)
            raise


def run(action, release):
    svc = services()
    baseline = preflight()
    before = both()
    state = STATES[step(before)]
    if release.series == 'r79':
        require(state.services and state.enrollment, 'R79 account services required')
        require(action!='rollback' or state.trial, 'pause new student grants before reverting the templates')
    elif release.series == 'r73':
        require(state == STATES['gpu'], 'unexpected backend state')
    else:
        require(state.api == STATES['student-api'].api, 'unknown backend release')
        require(not (state.enrollment and action == 'rollback'), 'disable new enrollments first')
    require(release.tools.versions() == release.target, 'candidate version changed')
    for name in release.target:
        release.tools.archive(name)
    for env in TRIAL_ENVIRONMENTS:
        release.tools.check_receipt(env)
    existing = running()
    document = catalog(release)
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
        require(ws.active() == release.previous, 'prepare requires the previous active templates')
        if action == 'prepare':
            register_versions(release, document, verify_only=False)
            register_versions(release, document, verify_only=True)
        prepare(release, before[policy], name, action == 'check', lambda: check(release.previous))
    else:
        require(any(v['name'] == name and v['configMap']['name'] == name for v in before[policy]['spec']['volumes']),
                'catalog not mounted')
        if action != 'rollback':
            register_versions(release, document, verify_only=True)
        if action == 'verify':
            check(release.target)
        else:
            promote(release, action == 'rollback', check)
    print('PASS', action, name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'prepare', 'release', 'verify', 'rollback'))
    parser.add_argument('--series', choices=('r71', 'r73', 'r79'), default='r71')
    args = parser.parse_args()
    os.umask(0o077)
    with maintenance(DIRECTORY / 'backend.lock', services().build.target / 'trial.lock'):
        run(args.action, release_plan(args.series))

"""Migrate R262 portal assets without changing any route, entry release or history count."""
import argparse
import json
import os
from pathlib import Path
import sys

OPS = Path(__file__).resolve().parent
sys.path.insert(0, str(OPS))

from maintenance_lock import maintenance
import portal_assets as portal
from portal_assets import NS
import portal_encoding
from portal_manifest import verify_catalog
from portal_mounts import ENTRY, PREFIX, SERVER_MAP, Layout, compose, layout
import portal_retention as retention
from lab_health.edge import PORTAL as PORTAL_LABEL
from recovery02 import kube
from release_bundle import deploy, require

# Pin the one-time migration rather than guessing which previous releases must
# be protected. Future publications inherit the format from their template.
ENTRIES = ('portal-r235-a5c304096cab', 'portal-r259-42e1ba319f3f', 'portal-r262-dd916a7920d1')


def stages(plan, bundles, entries=ENTRIES):
    """Move cold files first. If a file is shared, wait for its most recent consumer."""
    retention.baseline(plan, entries)
    phases = {key: 0 for key in plan.releases}
    for group, entry in enumerate(entries, start=1):
        phases[entry] = group
        for ref in json.loads(bundles[entry][ENTRY[1]])['files']:
            if ref['path'].startswith('assets/'):
                phases[plan.assets[ref['path'][7:]]] = group
    return [Layout(plan.active, plan.assets, frozenset(key for key, phase in phases.items() if phase <= step))
            for step in sorted(set(phases.values()))]


def packed(plan, bundles):
    """Drop unprojected duplicates only after checking every manifest."""
    verify_catalog(plan.assets, bundles)
    result = {
        label: {key: value for key, value in files.items()
                if key in ENTRY or plan.assets.get(key) == label}
        for label, files in bundles.items()
    }
    retention.require_same(plan, bundles, result)
    return result


def projected(plan, raw, encoded):
    return {key: encoded[key] if key in plan.compressed else raw[key] for key in plan.releases}


def verify_http(plan, contents):
    require(layout(portal.template()) == plan, 'portal template drift after rollout')
    portal.verify_files(plan, contents)
    for name, owner in plan.assets.items():
        if owner in plan.compressed:
            data = portal.fetch('assets/' + name, compressed=True)
            require(portal_encoding.decode_one(data, portal_encoding.LIMIT) == contents[owner][name].encode(),
                    'compressed HTTP response mismatch ' + name)
    print('PASS HTTP compressed files', sum(v in plan.compressed for v in plan.assets.values()), flush=True)


def prepare(start, raw, *, reverse, dry):
    encoded = packed(start, raw)
    if reverse:
        intended = dict(raw)
    else:
        intended = {SERVER_MAP: portal_encoding.server(), **{PREFIX + key: files for key, files in encoded.items()}}
    reserved = retention.reserve(intended)
    for name, data in intended.items():
        reply = portal.archive(name, data, dry=dry, reserved=reserved)
        require(reply == data, 'unexpected stored object ' + name)
    print('PASS immutable portal objects', len(intended), 'preview' if dry else 'checked', flush=True)
    return encoded


def migrate(*, apply, reverse=False):
    initial, _ = retention.workloads()
    before = initial['spec']['template']
    require(before == portal.template(), 'portal changed')
    start = layout(before)
    retention.baseline(start, ENTRIES)
    raw = retention.raw_releases(start, save=apply)
    current = retention.live(start) if start.compressed else raw
    retention.require_same(start, raw, current)
    verify_http(start, current)
    steps = [Layout(start.active, start.assets), *stages(start, raw)]
    require(start in steps, 'unknown transition')
    index = steps.index(start)
    todo = list(reversed(steps[:index])) if reverse else steps[index+1:]
    if not todo:
        print('No change required.')
        return
    encoded = prepare(start, raw, reverse=reverse, dry=True)
    for plan in todo:
        proposed = compose(before, plan.active, plan.assets, compressed=plan.compressed)
        deploy(NS, NS, before, proposed, None, dry=True)
    if not reverse:
        from portal_compression_trial import check
        check([steps[1], steps[-1]], encoded)
    if not apply:
        print('PASS preview only. No changes to serving portal.')
        return
    retention.unchanged(initial)
    prepare(start, raw, reverse=reverse, dry=False)
    for plan in todo:
        require(portal.template() == before, 'portal changed before switch')
        proposed = compose(before, plan.active, plan.assets, compressed=plan.compressed)
        expected = projected(plan, raw, encoded)

        def check_current():
            require(retention.live(plan) == expected, 'projected release changed')
            verify_http(plan, expected)

        print('Switching', len(plan.compressed), 'of', len(plan.releases), 'sources to gzip', flush=True)
        deploy(NS, NS, before, proposed, check_current)
        before = proposed
    print('PASS portal delivery changed, original public routes retained', flush=True)


def run(action, *, apply):
    kube.context()
    if action == 'retire':
        return retention.retire(ENTRIES, apply=apply, successor=PORTAL_LABEL)
    return migrate(apply=apply, reverse=action == 'reverse')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['migrate', 'reverse', 'retire'])
    parser.add_argument('--apply', action='store_true', help='otherwise only run validation and preview')
    args = parser.parse_args()
    with maintenance(OPS.parents[1] / 'target/r71/backend.lock'):
        run(args.action, apply=args.apply)


if __name__ == '__main__':
    main()

"""Stage and exercise the official CPU and T4 workspace templates.

New versions are inactive until both the catalog and the trials have passed.
The only build transitions here belong to the dedicated QA account.
"""
import argparse
import fcntl
import functools
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import uuid

OPS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(OPS / 'r71'), str(OPS)]
import template_bundle as bundle
from r71 import service_state as backend
from r71.cluster_checks import preflight
from r71.rollout_tools import DIRECTORY
from release_bundle import k, require
from r71.rollout_tools import services, templates, trials, TRIAL_ENVIRONMENTS
from r71.versions import STUDENT_API

FOLDER = DIRECTORY / 'templates'
PINS = {
    'lab-cpu-small': '024351e7e4d07658b04375334395e8ba29ed0bdb8e99480ebf82f8ab244ebe61',
    'lab-gpu-t4': '9d3d48ccab1bb6eecb7cdd020d6c69deb7dd1dc9f5258d997ad34e453de30d1d',
}


@functools.cache
def archive(name):
    result = bundle.build(name, templates().build(name), services().members)
    require(bundle.digest(result) == PINS[name], 'unexpected candidate digest')
    with tarfile.open(fileobj=io.BytesIO(result)) as source:
        tf = source.extractfile('main.tf').read()
    formatted = subprocess.run([bundle.ROOT.parent / 'toolchain/bin/terraform', 'fmt', '-no-color', '-'],
                               input=tf, capture_output=True, timeout=20, check=True)
    require(formatted.stdout == tf, 'invalid or unformatted Terraform')
    return result


def marker(name):
    return FOLDER / (name + '-' + PINS[name][:14] + '.json')


def source_versions():
    return {name: dict(templates().r.old[name], new_version=services().versions[name]) for name in PINS}


def version(name):
    svc = services()
    record = json.loads(marker(name).read_text())
    require(record['sha'] == PINS[name] and record['original'] == svc.versions[name], 'incorrect template receipt')
    candidate = str(uuid.UUID(record['id']))
    require(candidate not in svc.versions.values(), 'candidate matches existing template')
    return candidate


def versions():
    return {name: version(name) for name in PINS}


def active():
    api = services().tpl.w
    with api.login(api.a) as session:
        result = {}
        for name, record in source_versions().items():
            template = api.api(session, '/api/v2/templates/' + record['template_id'])
            require(template['name'] == name, 'template name changed')
            result[name] = template['active_version_id']
        return result


def stage():
    svc = services()
    previous = templates()
    require(active() == svc.versions, 'active template changed')
    svc.pin.first.owner()
    svc.pin.verify(svc.versions)
    with previous.maintenance() as admin:
        for name, old in source_versions().items():
            previous.tpl.t.stage(admin, archive(name), old, marker(name), name, 'r71-files-', existing_exchange=True)
            print('PASS inactive candidate', name, version(name))
    require(active() == svc.versions, 'unexpected active version')


def candidate(env):
    registry = templates().r
    name = registry.gpu if env == 'gpu' else registry.cpu
    vid = version(name)
    return trials().Candidate(vid, services().versions[name], bundle.CLI_DIGEST,
                           FOLDER / f'{env}-{vid}.json', 'r71', exchange=True)


def check_receipt(env):
    plan = candidate(env)
    receipt = json.loads(plan.receipt.read_text())
    require(receipt['vid'] == plan.version and receipt['env'] == env and
            receipt.get('verified') and receipt.get('deleted'), 'unfinished QA trial: ' + env)
    if env == 'gpu':
        require(receipt.get('revoked') and receipt.get('restored'), 'QA GPU entitlement not retired')


def test(env, cleanup=False):
    if not cleanup:
        require(active() == services().versions, 'test only inactive candidates')
        if env == 'gpu':
            check_receipt('cpu')
            check_receipt('code')
    api = services().tpl.w
    with api.login(api.a) as session:
        session.headers['X-CSRF-Token'] = api.unquote(next(c.value for c in session.cookies if c.name == 'csrf_token'))
        trials().run(session, env, cleanup=cleanup, candidate=candidate(env))
    if not cleanup:
        check_receipt(env)
        print('PASS QA workspace retired', env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'stage', 'test', 'cleanup', 'verify'))
    parser.add_argument('environment', nargs='?', choices=TRIAL_ENVIRONMENTS)
    args = parser.parse_args()
    if bool(args.environment) != (args.action in ('test', 'cleanup')):
        parser.error('use one of cpu, code, gpu only for test or cleanup')
    os.umask(0o077)
    FOLDER.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (services().build.target / 'trial.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_NB | fcntl.LOCK_EX)
        if args.action == 'cleanup':
            require(k('config', 'current-context') == 'kubernetes-admin@lab-gpu-cloud', 'cluster context')
            return test(args.environment, cleanup=True)
        for name in PINS:
            print('PASS deterministic template', name, bundle.digest(archive(name)))
        if args.action == 'build':
            return
        preflight()
        require(backend.STATES[backend.step(backend.both())].api == STUDENT_API, 'backend version')
        if args.action == 'stage':
            stage()
        elif args.action == 'test':
            test(args.environment)
        else:
            for env in TRIAL_ENVIRONMENTS:
                check_receipt(env)
            print('PASS verified three template trials')


if __name__ == '__main__':
    main()

"""Verify and stage two inactive, byte-pinned R79 workspace candidates."""

import argparse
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
sys.path[:0] = [str(OPS / 'r79'), str(OPS / 'r73'), str(OPS)]
import student_template
import status_templates as previous
from r71.cluster_checks import preflight
from r71.service_state import both, step
from r71.rollout_tools import DIRECTORY
from release_bundle import k, require
from r71.rollout_tools import services, templates
import student_access
from maintenance_lock import maintenance
from r71.versions import R73_TEMPLATES as BASE, R79_ARCHIVES as PINS

ROOT = OPS.parents[1]
FOLDER = ROOT / 'target/r79-operator/templates'
digest = previous.digest


def build(name):
    members = services().members
    output = io.BytesIO()
    with (
        tarfile.open(fileobj=io.BytesIO(previous.archive(name))) as src,
        tarfile.open(fileobj=output, mode='w') as dst,
    ):
        require(src.getnames().count('main.tf') == 1, 'missing unique template')
        for item in src:
            if item.name != 'main.tf':
                dst.addfile(item, src.extractfile(item) if item.isfile() else None)
                continue
            old = src.extractfile(item).read().decode()
            edited = student_template.render(old, members)
            fmt = subprocess.run(
                [ROOT.parent / 'toolchain/bin/terraform', 'fmt', '-no-color', '-'],
                input=edited.encode(),
                capture_output=True,
                check=True,
                timeout=25,
            )
            require(fmt.stdout.decode().split() == edited.split(), 'formatting changed a token')
            item.size = len(fmt.stdout)
            dst.addfile(item, io.BytesIO(fmt.stdout))
    return output.getvalue()


@functools.cache
def archive(name):
    body = build(name)
    require(digest(body) == PINS[name], 'unexpected R79 workspace archive')
    return body


def marker(name):
    return FOLDER / (name + '-' + PINS[name][:14] + '.json')


def source_versions():
    return {
        name: dict(record, new_version=BASE[name]) for name, record in previous.source_versions().items()
    }


def versions():
    result = {}
    for name in BASE:
        row = json.loads(marker(name).read_text())
        require(row['sha'] == PINS[name] and row['original'] == BASE[name], 'R79 candidate changed')
        result[name] = str(uuid.UUID(row['id']))
    require(
        len(set(result.values())) == len(BASE) and not set(result.values()) & set(BASE.values()),
        'duplicate candidate',
    )
    return result


def check_receipt(env):
    # All the separate terminal/CLI checks are part of the named pilot.
    directory = FOLDER.parent
    student_access.require_acceptance(k, directory)
    report = json.loads((directory / 'evidence/accepted.json').read_text())
    candidates = versions()
    require(
        report['workspace_busy']
        and report['templates']['revoked'] == candidates['lab-cpu-small']
        and report['templates'][env] == candidates['lab-gpu-t4' if env == 'gpu' else 'lab-cpu-small'],
        'check R79 owner-aware workspace trial before promotion',
    )


def stage():
    svc = services()
    require(step(both()) == 'account-pilot', 'stage only on restricted student pilot')
    require(previous.versions() == previous.prior.active() == BASE, 'template baseline')
    svc.pin.first.owner()
    svc.pin.verify(BASE)
    tools = templates()
    with tools.maintenance() as admin:
        for name, old in source_versions().items():
            tools.tpl.t.stage(
                admin, archive(name), old, marker(name), name, 'r79-student-', existing_exchange=True
            )
    require(previous.prior.active() == BASE, 'active versions changed')
    print('PASS inactive candidates', versions())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['build', 'stage', 'verify'])
    action = parser.parse_args().action
    from workspace_templates import verify_original
    os.umask(0o077)
    for name in BASE:
        body = archive(name)
        verify_original(name, body)
        value = digest(body)
        print(name, value)
    if action == 'build':
        return
    FOLDER.mkdir(mode=0o700, parents=True, exist_ok=True)
    with maintenance(DIRECTORY / 'backend.lock'):
        preflight()
        if action == 'stage':
            stage()
        else:
            print('PASS candidates', versions())


if __name__ == '__main__':
    main()

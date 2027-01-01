"""Immutable build identities. Row order is the approved deployment order."""

import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple


@dataclass(frozen=True)
class Version:
    source: str
    digest: str


class Step(NamedTuple):
    name: str
    service: str
    version: Version


POLICY = 'lab-policy'
RUNTIME = 'lab-runtime'
FIELDS = {POLICY: 'api', RUNTIME: 'controller'}


def validate_identity(name: str, service: str):
    if service not in FIELDS or not re.fullmatch(r'r[0-9]+[a-z]?', name):
        raise ValueError('invalid maintenance step')


def validate(step: Step):
    validate_identity(step.name, step.service)
    if not re.fullmatch('[0-9a-f]{40}', step.version.source) or not re.fullmatch(
        '[0-9a-f]{64}', step.version.digest
    ):
        raise ValueError('use full Git revision and binary digest')


def read_steps(stream) -> tuple[Step, ...]:
    rows = csv.reader(stream, strict=True)
    if next(rows, None) != ['step', 'service', 'source', 'sha256']:
        raise ValueError('unexpected release columns')
    steps = []
    seen_names, seen_builds = set(), set()
    for number, row in enumerate(rows, 2):
        try:
            name, service, source, digest = row
            step = Step(name, service, Version(source, digest))
            validate(step)
            if name in seen_names or (service, digest) in seen_builds:
                raise ValueError('duplicate step or service binary')
        except ValueError as exc:
            raise ValueError(f'invalid backend release row {number}: {exc}') from exc
        seen_names.add(name)
        seen_builds.add((service, digest))
        steps.append(step)
    if not steps:
        raise ValueError('missing backend records')
    return tuple(steps)


with Path(__file__).with_name('backend.csv').open(encoding='ascii', newline='') as stream:
    STEPS = read_steps(stream)

BY_NAME = {step.name: step for step in STEPS}


def since(name: str, service: str) -> frozenset[Version]:
    """Capabilities start on one exact service release and persist on subsequent builds."""
    marker = BY_NAME[name]
    if marker.service != service:
        raise ValueError(f'{name} is not a release of {service}')
    return frozenset(s.version for s in STEPS[STEPS.index(marker) :] if s.service == service)

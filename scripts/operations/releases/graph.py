"""Build and validate the supported upgrade graph without cluster or Git access."""

from dataclasses import replace
from itertools import pairwise

from . import initial
from .catalog import FIELDS, POLICY, RUNTIME, STEPS, Step, validate


def maintenance_path(states, start, releases):
    """Extend a known state one binary at a time, each with its own web switch."""
    result = dict(states)
    previous = start
    paths = []
    for name, app, pin in releases:
        validate(Step(name, app, pin))
        if name in result:
            raise ValueError('duplicate maintenance step')
        current = result[previous]
        if not current.web or current.trial or current.binary(app).digest == pin.digest:
            raise ValueError('start from a full release and change one binary')
        if any(pin.digest == old.binary(app).digest for old in result.values()):
            raise ValueError('previous binary already has an explicit release contract')
        updated = replace(current, **{FIELDS[app]: pin})
        disabled = name + '-web-off'
        if disabled in result:
            raise ValueError('duplicate web control')
        result[name] = updated
        result[disabled] = replace(updated, web=False)
        paths.append((previous, name, disabled))
        previous = name
    return result, tuple(paths), previous


def validate_paths(states, paths):
    """Reject unconnected stages and paths that change multiple settings."""
    edges = set()
    neighbors = {name: set() for name in states}
    for path in paths:
        if len(path) < 2:
            raise ValueError('empty release path')
        for left, right in pairwise(path):
            if left not in states or right not in states:
                raise ValueError('undefined release step')
            a, b = states[left], states[right]
            changes = sum(
                getattr(a, field) != getattr(b, field)
                for field in ('api', 'controller', 'enabled', 'enrollment', 'hardware', 'web')
            )
            # On the historical first account rollout, trial was an activation
            # choice in the new binary. It did not exist in the old binary.
            if a.services and b.services and a.trial != b.trial:
                changes += 1
            if changes != 1 or (right, left) in edges or (left, right) in edges:
                raise ValueError(f'invalid or repeated transition {left} to {right}')
            edges.add((left, right))
            neighbors[left].add(right)
            neighbors[right].add(left)
    visited = set()
    pending = [next(iter(states))] if states else []
    while pending:
        stage = pending.pop()
        if stage not in visited:
            visited.add(stage)
            pending.extend(neighbors[stage] - visited)
    if not edges or visited != states.keys():
        raise ValueError('unconnected release step')
    return frozenset(edges)


STATES, MAINTENANCE_PATHS, CURRENT_STEP = maintenance_path(initial.STATES, 'r90', STEPS)
CURRENT = STATES[CURRENT_STEP]
PATHS = (*initial.PATHS, *MAINTENANCE_PATHS)
FORWARD = validate_paths(STATES, PATHS)
EDGES = frozenset(frozenset(pair) for pair in FORWARD)


def transition(before, after):
    """Only one verified binary or admission switch can change at a time."""
    if frozenset((before, after)) not in EDGES:
        raise ValueError('select the adjacent release step')
    left, right = STATES[before], STATES[after]
    return RUNTIME if left.controller != right.controller or left.web != right.web else POLICY


def requires_empty_roster(left, right):
    # The previous controllers do not own all of the new PVC selections.
    return (left.supports_students and not right.supports_students) or (
        left.daily_homes and not right.daily_homes
    )

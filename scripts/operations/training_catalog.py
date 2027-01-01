"""Read the compiled training contract for deployment and node diagnostics.

The Go package owns validation of the catalogue and the selection rules.
Operational probes only compare identities and public capabilities against it.
"""

from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path('services/training-hardware/catalog.json')


@lru_cache
def profiles(source=None):
    if source is None:
        data = (ROOT / SOURCE).read_bytes()
    else:
        if not re.fullmatch('[0-9a-f]{40}', source):
            raise ValueError('expected a pinned commit')
        data = subprocess.check_output(
            ['git', 'cat-file', 'blob', source + ':' + str(SOURCE)], cwd=ROOT, timeout=10
        )
    records = json.loads(data)
    if (
        not isinstance(records, list)
        or not records
        or any(not isinstance(r, dict) or not r for r in records)
    ):
        raise ValueError('invalid training catalogue')
    return tuple(records)


def environments(node):
    rows = tuple(p for p in profiles() if p['gpu_type_id'] == node.gpu_type_id)
    if not rows:
        raise ValueError('unknown compute host GPU')
    return rows


@lru_cache
def pairs(source):
    """Commits before distributed training have no qualified host pairs."""
    if not re.fullmatch('[0-9a-f]{40}', source):
        raise ValueError('expected a pinned commit')
    filename = str(SOURCE.with_name('pairs.json'))
    present = subprocess.check_output(
        ['git', 'ls-tree', '--name-only', source, '--', filename], cwd=ROOT, timeout=10
    )
    if not present:
        return ()
    data = subprocess.check_output(
        ['git', 'cat-file', 'blob', source + ':' + filename], cwd=ROOT, timeout=10
    )
    rows = json.loads(data)
    if not isinstance(rows, list) or any(not isinstance(r, dict) or not r for r in rows):
        raise ValueError('invalid training pairs')
    return tuple(rows)


def compatible(api_source, controller_source):
    """An updated controller must still accept every combination offered by Policy."""
    approved = profiles(controller_source)
    groups = pairs(controller_source)
    return all(row in approved for row in profiles(api_source)) and all(
        row in groups for row in pairs(api_source)
    )


def matches(caps, source):
    """Preserve priority order and exact software identities. Capacity can change."""
    expected = profiles(source)
    visible = caps.get('profiles')
    return (
        caps.get('launchers') == ['python', 'torchrun']
        and isinstance(visible, list)
        and len(visible) == len(expected)
        and all(
            isinstance(actual, dict)
            and all(type(actual.get(k)) is type(v) and actual[k] == v for k, v in wanted.items())
            for wanted, actual in zip(expected, visible, strict=True)
        )
    )

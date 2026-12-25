"""Private, single-purpose connection between the student queue and its consumer.

The server receives only a random token. Keep the operator and the cluster API
outside Policy. This is additive and never replaces a credential on re-run.
"""

from base64 import b64decode, b64encode
import copy
import json
import re
import secrets

SECRET = 'lab-student-sync'
ENV = 'LAB_POLICY_STUDENT_SYNC_TOKEN'
PILOT_ENV = 'LAB_POLICY_STUDENT_PILOT'
LABELS = {'app.kubernetes.io/managed-by': 'lab-student-release'}
REFERENCE = dict(name=ENV, valueFrom=dict(secretKeyRef=dict(name=SECRET, key='token')))


PILOT = dict(name=PILOT_ENV, valueFrom=dict(secretKeyRef=dict(name=SECRET, key='pilot')))


def sync_mount(template, enabled, *, pilot=False, change=False):
    if pilot and not enabled:
        raise ValueError('a pilot must have a private student consumer')
    spec = template['spec']
    (main,) = spec['containers']
    for init in spec.get('initContainers', []):
        if any(v.get('name') in (ENV, PILOT_ENV) or points_at_sync(v) for v in init.get('env', [])):
            raise ValueError('student credential on init container')
    if any(vol.get('secret', {}).get('secretName') == SECRET for vol in spec.get('volumes', [])):
        raise ValueError('unexpected mounted student credential')
    entries = main['env']
    wanted = ([REFERENCE] if enabled else []) + ([PILOT] if pilot else [])
    if change:
        for config in (REFERENCE, PILOT):
            if config in entries and config not in wanted:
                entries.remove(config)
            elif config not in entries and config in wanted:
                entries.append(copy.deepcopy(config))
    found = [item for item in entries if item['name'] in (ENV, PILOT_ENV) or points_at_sync(item)]
    if found != wanted:
        raise ValueError('student sync configuration changed')


def points_at_sync(item):
    return item.get('valueFrom', {}).get('secretKeyRef', {}).get('name') == SECRET


def validate(item):
    meta = item['metadata']
    if (
        meta.get('name') != SECRET
        or meta.get('namespace') != 'lab-policy'
        or meta.get('labels') != LABELS
        or meta.get('deletionTimestamp')
        or item.get('type') != 'Opaque'
        or not item.get('immutable')
        or set(item.get('data', {})) != {'token', 'pilot'}
        or not re.fullmatch(b'r79qa-[a-f0-9]{10}', b64decode(item['data']['pilot'], validate=True))
        or not re.fullmatch(b'[a-f0-9]{64}', b64decode(item['data']['token'], validate=True))
    ):
        raise ValueError('unexpected student sync secret')


def ensure(k, action):
    if action not in ('check', 'stage', 'release', 'verify'):
        raise ValueError('unknown release action')
    query = ('-n', 'lab-policy', 'get', 'secret', SECRET, '--ignore-not-found', '-o', 'json')
    raw = k(*query)
    if not raw:
        if action != 'stage':
            if action == 'check':
                return
            raise ValueError('stage student sync before release')
        data = dict(
            token=b64encode(secrets.token_hex(32).encode()).decode(),
            pilot=b64encode(('r79qa-' + secrets.token_hex(5)).encode()).decode(),
        )
        item = dict(
            apiVersion='v1',
            kind='Secret',
            type='Opaque',
            immutable=True,
            metadata=dict(name=SECRET, namespace='lab-policy', labels=LABELS),
            data=data,
        )
        k('create', '-f', '-', '-o', 'name', obj=item)
        raw = k(*query)
        if json.loads(raw)['data'] != data:
            raise ValueError('student sync readback failed')
    validate(json.loads(raw))
    print('PASS private student sync credential')


def trial(item):
    validate(item)
    return b64decode(item['data']['pilot'], validate=True).decode()


def require_acceptance(k, directory):
    # This local readback is produced by the single-account acceptance, never by
    # an administrator API request or the worker itself.
    account = trial(json.loads(k('-n', 'lab-policy', 'get', 'secret', SECRET, '-o', 'json')))
    result = directory / 'evidence' / 'accepted.json'
    if not result.is_file() or result.is_symlink() or result.stat().st_mode & 0o077:
        raise ValueError('complete the R79 pilot first')
    row = json.loads(result.read_text())
    if row.get('username') != account or any(
        row.get(key) is not True
        for key in (
            'identity',
            'advisors',
            'gpu',
            'exchange',
            'projects',
            'busy',
            'reopened',
            'graduated',
            'retained',
        )
    ):
        raise ValueError('incomplete student pilot')

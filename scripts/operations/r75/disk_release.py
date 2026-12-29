"""Versioned filesystem counters. No additional roles, service or host listener."""
from copy import deepcopy
import json
import time

from . import disk_projection as projection
from .mounted import MAX_AGE, RETENTION, valid

VOLUME = dict(name=projection.NAME, configMap=dict(name=projection.NAME, optional=True, defaultMode=420))
MOUNT = dict(name=projection.NAME, readOnly=True, mountPath='/etc/lab-mounted-disks')


def mount(template, enabled, *, change=False):
    """Mount the whole directory, never subPath, to follow atomic Kubelet updates."""
    spec = template['spec']
    for items, item in ((spec['volumes'], VOLUME), (spec['containers'][0]['volumeMounts'], MOUNT)):
        def matches():
            return [row for row in items if row['name'] == projection.NAME
                    or row.get('mountPath') == MOUNT['mountPath']]
        if change:
            if matches() != ([] if enabled else [item]):
                raise ValueError('conflicting disk projection')
            if enabled:
                items.append(deepcopy(item))
            else:
                items.remove(item)
        if matches() != ([item] if enabled else []):
            raise ValueError('mounted disk projection drift')


def summary(config, now):
    data = projection.decode(config)
    rows = data['volumes']
    if not -5 <= now - data['at'] <= 155:
        raise ValueError('expired filesystem collector')
    if any(not valid(row, data['at'], RETENTION) for row in rows.values()):
        raise ValueError('inconsistent filesystem sample')
    samples = [row for row in rows.values() if valid(row, data['at'], MAX_AGE)]
    if len(samples) < data['sampled']:
        raise ValueError('missing samples')
    return data['sampled'], data['mounted'], sum(
        min(row['free_files'] / row['files'], row['available'] / row['total']) < .05 for row in samples
    )


def ensure(k, action):
    if action not in ('check', 'stage', 'release', 'verify'):
        raise ValueError('invalid disk projection action')
    opts = ('-n', projection.NAMESPACE, '-o', 'json')
    query = ('get', 'configmap', projection.NAME, '--ignore-not-found', *opts)
    raw = k(*query)
    if not raw:
        if action not in ('check', 'stage'):
            raise ValueError('stage disk projection before enabling it')
        create = ('create', '-f', '-', *opts)
        candidate = projection.template()
        dry = json.loads(k(*create, '--dry-run=server', obj=candidate))
        if dry['data'] != candidate['data'] or dry['metadata'].get('labels') != projection.LABELS:
            raise ValueError('unrecognized disk projection')
        if action == 'check':
            print('PASS disk counters server validation')
            return
        k(*create, obj=candidate)
        raw = k(*query)
    config = json.loads(raw)
    projection.decode(config)
    if action in ('release', 'verify'):
        sampled, expected, _ = summary(config, int(time.time()))
        if sampled != expected:
            raise ValueError('incomplete mounted filesystem measurements')
        print(f'PASS mounted disk counters {sampled}/{expected}', flush=True)

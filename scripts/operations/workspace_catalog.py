"""Compare the portal's reviewed template profiles to Coder's public choices."""

import json
from pathlib import Path

from compute_fleet import NODES

SOURCE = Path('services/lab-policy/internal/model/workspace_templates.json')


def profiles(data):
    items = json.loads(data)
    if not isinstance(items, list) or not items:
        raise ValueError('empty interactive template contract')
    result = {}
    for item in items:
        name, pool = item['slug'], item['pool']
        cards, kind = item['max_cards'], item['gpu_type_id']
        if not name or name in result or type(cards) is not int:
            raise ValueError('invalid or duplicate interactive template')
        if pool == 'cpu':
            if kind or cards:
                raise ValueError('CPU template cannot declare GPU hardware')
        elif pool != 'gpu-standard' or not kind or cards < 1:
            raise ValueError('unsupported interactive GPU contract')
        result[name] = item
    return result


PROFILES = profiles((Path(__file__).resolve().parents[2] / SOURCE).read_bytes())


def checked_parameters(template, parameters, nodes=NODES):
    """Return the same hardware fields that the active catalog must publish."""
    fields = {p['name']: p for p in parameters}
    if len(fields) != len(parameters) or not {'cpu', 'memory', 'environment'} <= fields.keys():
        raise ValueError('missing or ambiguous workspace parameter')

    def choices(key):
        field = fields.get(key, {})
        values = [v['value'] for v in field.get('options', ())]
        if field.get('type') != 'string' or not values or len(set(values)) != len(values):
            raise ValueError(f'invalid workspace parameter choices for {key}')
        return set(values)

    hosts = choices('host')
    if 'auto' not in hosts or hosts - {'auto'} - nodes.keys():
        raise ValueError('unknown workspace host or missing auto selection')
    maximum = template['max_cards']
    if choices('gpu_count') != {str(n) for n in range(maximum + 1)}:
        raise ValueError('workspace GPU counts changed')
    kind = template['gpu_type_id']
    if kind:
        if choices('gpu_type_id') != {kind}:
            raise ValueError('workspace GPU type changed')
        if not any(node.gpu_type_id == kind and node.cards >= maximum for node in nodes.values()):
            raise ValueError('workspace card limit exceeds single-node hardware')
    elif 'gpu_type_id' in fields:
        raise ValueError('CPU template gained a GPU type selector')
    return fields, dict(pool=template['pool'], gpu_type_ids=[kind] if kind else [], max_gpu_cards=maximum)

"""Exercise direct workspace templates offline, including a hypothetical node."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from compute_fleet import Node
from r71.versions import TEMPLATES
from workspace_catalog import PROFILES, checked_parameters, profiles


def parameter(name, *values):
    return {'name': name, 'type': 'string', 'options': [{'value': v} for v in values]}


def params(kind, maximum):
    fields = [
        parameter('environment', 'dev'),
        parameter('cpu'),
        parameter('memory'),
        parameter('host', 'auto'),
        parameter('gpu_count', *map(str, range(maximum + 1))),
    ]
    if kind:
        fields.append(parameter('gpu_type_id', kind))
    return fields


class Templates(unittest.TestCase):
    def test_all_reviewed_templates_can_run_on_the_registered_fleet(self):
        self.assertEqual(set(TEMPLATES), set(PROFILES))
        for name, entry in PROFILES.items():
            with self.subTest(name=name):
                _, hardware = checked_parameters(entry, params(entry['gpu_type_id'], entry['max_cards']))
                self.assertEqual(hardware['max_gpu_cards'], entry['max_cards'])
                self.assertEqual(hardware['pool'], entry['pool'])
                self.assertEqual(
                    hardware['gpu_type_ids'], [entry['gpu_type_id']] if entry['gpu_type_id'] else []
                )

    def test_eight_cards_on_one_node_not_four_plus_four(self):
        kind = 'example-80gb'
        template = dict(slug='lab-gpu-example', pool='gpu-standard', gpu_type_id=kind, max_cards=8)
        fields = params(kind, 8)
        eight = {'one': Node('one', kind, 8, False)}
        _, hw = checked_parameters(template, fields, eight)
        self.assertEqual(hw['max_gpu_cards'], 8)
        two = {name: Node(name, kind, 4, False) for name in ('one', 'two')}
        with self.assertRaisesRegex(ValueError, 'single-node'):
            checked_parameters(template, fields, two)
        for change in (
            params(kind, 7),
            params('wrong-type', 8),
            fields + [fields[0]],
            [p for p in fields if p['name'] != 'host'],
            fields[:4] + fields[5:],
        ):
            with self.assertRaises(ValueError):
                checked_parameters(template, change, eight)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            profiles(json.dumps([template, template]))
        with self.assertRaises(ValueError):
            profiles(json.dumps([dict(template, max_cards=True)]))

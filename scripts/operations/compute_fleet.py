"""Approved compute targets. A new GPU host does not inherit storage duties."""

from dataclasses import dataclass
import json
from pathlib import Path
import re

SOURCE = Path('services/training-hardware/fleet.json')
NAME = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')
TYPE = re.compile(r'[a-z0-9][a-z0-9.+_-]{0,95}')


@dataclass(frozen=True)
class Node:
    name: str
    gpu_type_id: str
    cards: int
    storage: bool


def parse(data):
    entries = json.loads(data)
    if not isinstance(entries, list) or not entries:
        raise ValueError('empty compute inventory')
    approved = {}
    for entry in entries:
        node = Node(**entry)
        if (
            not NAME.fullmatch(node.name)
            or node.name.startswith('lab-control-')
            or node.name in approved
            or not TYPE.fullmatch(node.gpu_type_id)
            or type(node.cards) is not int
            or node.cards < 1
            or type(node.storage) is not bool
        ):
            raise ValueError('invalid compute inventory entry')
        approved[node.name] = node
    if sum(n.storage for n in approved.values()) < 2:
        raise ValueError('experiment volumes require two separate storage hosts')
    return approved


NODES = parse((Path(__file__).resolve().parents[2] / SOURCE).read_bytes())
COMPUTE = frozenset(NODES)
STORAGE = frozenset(n.name for n in NODES.values() if n.storage)

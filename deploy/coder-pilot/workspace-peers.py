"""Render same-owner network policies for enrolled Coder users."""

import argparse
import json
from pathlib import Path
from uuid import UUID


def render(namespace, owners):
    if not owners or not all(str(UUID(owner)) == owner for owner in owners):
        raise ValueError("expected canonical Coder owner UUIDs")
    items = []
    for owner in sorted(set(owners)):
        selector = {"matchLabels": {"app": "coder-workspace", "lab.example/coder-owner": owner}}
        peer = {"podSelector": selector}
        tcp = [{"protocol": "TCP"}]
        items.append({
            "apiVersion": "networking.k8s.io/v1",
            "kind": "NetworkPolicy",
            "metadata": {
                "name": f"coder-peer-{owner}",
                "namespace": namespace,
                "labels": {"app.kubernetes.io/part-of": "lab-coder-pilot"},
            },
            "spec": {
                "podSelector": selector,
                "policyTypes": ["Ingress", "Egress"],
                "ingress": [{"from": [peer], "ports": tcp}],
                "egress": [{"to": [peer], "ports": tcp}],
            },
        })
    return {"apiVersion": "v1", "kind": "List", "items": items}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--namespace", default="lab-coder-pilot-ws")
    parser.add_argument("personal_homes", type=Path, help="JSON object keyed by enrolled Coder owner UUID")
    args = parser.parse_args()
    homes = json.loads(args.personal_homes.read_text())
    if not isinstance(homes, dict):
        parser.error("expected a personal_homes object")
    print(json.dumps(render(args.namespace, homes.keys()), indent=2))

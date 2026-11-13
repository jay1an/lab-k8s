"""Render same-account network policy for enrolled Coder users.

Two modes:

  --namespace lab-coder-pilot-ws homes.json
      Legacy shared workspace namespace: one policy per owner, selected by the
      lab.example/coder-owner label. Kept for the migration window.

  --per-user desired-state.json
      Per-user namespace model: one policy per user namespace. Workspaces of
      the same account share a namespace, so intra-namespace TCP is allowed and
      cross-account traffic is blocked by the namespace boundary itself.

The runtime controller (services/lab-runtime) also emits this policy as part of
the namespace projection. This script stays useful for the legacy namespace and
for reviewing the exact rules without running the controller.
"""

import argparse
import json
import sys
from pathlib import Path
from uuid import UUID

WORKSPACE_APP = {"app": "coder-workspace"}


def _tcp():
    return [{"protocol": "TCP"}]


def render(namespace, owners):
    if not owners or not all(str(UUID(owner)) == owner for owner in owners):
        raise ValueError("expected canonical Coder owner UUIDs")
    items = []
    for owner in sorted(set(owners)):
        selector = {"matchLabels": {**WORKSPACE_APP, "lab.example/coder-owner": owner}}
        peer = {"podSelector": selector}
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
                "ingress": [{"from": [peer], "ports": _tcp()}],
                "egress": [{"to": [peer], "ports": _tcp()}],
            },
        })
    return {"apiVersion": "v1", "kind": "List", "items": items}


def render_per_user(state):
    """Render one intra-namespace policy per active account."""
    if state.get("version") != 1:
        raise ValueError("expected desired state version 1")
    items = []
    for user in state.get("users", []):
        user_id = user.get("user_id", "")
        if str(UUID(user_id)) != user_id:
            raise ValueError(f"user id {user_id!r} is not a canonical UUID")
        if user.get("status") != "active":
            continue
        peer = {"podSelector": {"matchLabels": WORKSPACE_APP}}
        items.append({
            "apiVersion": "networking.k8s.io/v1",
            "kind": "NetworkPolicy",
            "metadata": {
                "name": "coder-peer",
                "namespace": f"coder-u-{user_id}",
                "labels": {
                    "app.kubernetes.io/part-of": "lab-coder",
                    "lab.example/managed-by": "lab-runtime",
                },
            },
            "spec": {
                "podSelector": {"matchLabels": WORKSPACE_APP},
                "policyTypes": ["Ingress", "Egress"],
                "ingress": [{"from": [peer], "ports": _tcp()}],
                "egress": [{"to": [peer], "ports": _tcp()}],
            },
        })
    return {"apiVersion": "v1", "kind": "List", "items": items}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--namespace", default=None, help="legacy shared workspace namespace")
    parser.add_argument("--per-user", dest="per_user", type=Path, default=None,
                        help="desired state snapshot; renders one policy per user namespace")
    parser.add_argument("personal_homes", nargs="?", type=Path,
                        help="legacy JSON object keyed by Coder owner UUID")
    args = parser.parse_args(argv)

    if args.per_user is not None:
        state = json.loads(args.per_user.read_text())
        if not isinstance(state, dict):
            parser.error("expected a desired state object")
        try:
            rendered = render_per_user(state)
        except ValueError as error:
            parser.error(str(error))
        print(json.dumps(rendered, indent=2))
        return 0

    if args.namespace is None or args.personal_homes is None:
        parser.error("use --per-user STATE, or --namespace NS owner-map.json")
    homes = json.loads(args.personal_homes.read_text())
    if not isinstance(homes, dict):
        parser.error("expected a personal_homes object")
    try:
        rendered = render(args.namespace, homes.keys())
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(rendered, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

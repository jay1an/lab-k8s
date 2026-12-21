#!/usr/bin/env python3
"""Render (or print the withdrawal command for) one formal workspace's
least-privilege egress policy to the managed Python index."""
from __future__ import annotations
import argparse
import json
import sys
import uuid

NAME_PREFIX = "lab-pypi-"


def policy_name(workspace: str) -> str:
    return NAME_PREFIX + workspace


def workspace_policy(owner: str, workspace: str, index_namespace: str = "lab-python-index",
                     index_app: str = "lab-python-index", port: int = 8443) -> dict:
    owner_u, workspace_u = uuid.UUID(owner), uuid.UUID(workspace)
    if not owner_u.int or not workspace_u.int:
        raise ValueError("owner and workspace UUIDs must be non-zero")
    if not index_namespace or not index_app or port != 8443:
        raise ValueError("only the approved index namespace/app/TCP 8443 are supported")
    return {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {
            "name": policy_name(str(workspace_u)),
            "namespace": "coder-u-" + str(owner_u),
            "labels": {
                "app.kubernetes.io/part-of": "lab-python-index",
                "lab.example/managed-by": "lab-runtime",
                "lab.example/python-index-access": "workspace",
            },
            "annotations": {
                "lab.example/owner-id": str(owner_u),
                "lab.example/workspace-id": str(workspace_u),
                "lab.example/scope": "managed-python-index-https",
            },
        },
        "spec": {
            "podSelector": {"matchLabels": {
                "app": "coder-workspace",
                "lab.example/managed-by": "lab-runtime",
                "lab.example/owner-id": str(owner_u),
                "lab.example/workspace-id": str(workspace_u),
            }},
            "policyTypes": ["Egress"],
            "egress": [{
                "to": [{
                    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": index_namespace}},
                    "podSelector": {"matchLabels": {"app": index_app}},
                }],
                "ports": [{"protocol": "TCP", "port": port}],
            }],
        },
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--owner", required=True)
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--index-namespace", default="lab-python-index")
    ap.add_argument("--index-app", default="lab-python-index")
    ap.add_argument("--withdraw", action="store_true", help="print the exact withdrawal command, do not execute it")
    args = ap.parse_args(argv)
    try:
        policy = workspace_policy(args.owner, args.workspace, args.index_namespace, args.index_app)
    except ValueError as exc:
        ap.error(str(exc))
    if args.withdraw:
        print(f"kubectl -n {policy['metadata']['namespace']} delete networkpolicy {policy['metadata']['name']}")
        return 0
    print(json.dumps(policy, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

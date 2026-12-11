#!/usr/bin/env python3
"""Render two narrowly scoped IPv4 HTTPS policies for the R43 trial."""
import argparse
import json
from ipaddress import IPv4Network, collapse_addresses
from pathlib import Path

from render_egress import CLUSTER_EXCLUDES, NON_PUBLIC, canonical_uuid


def policy(owner, workspace, role, exclusions):
    return {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {
            "name": f"lab-egress-r43-{role}-{workspace}",
            "namespace": f"coder-u-{owner}",
            "labels": {
                "app.kubernetes.io/part-of": "lab-workspace-egress-r43",
                "lab.example/egress-pilot": "r43",
            },
            "annotations": {
                "lab.example/owner-id": owner,
                "lab.example/workspace-id": workspace,
                "lab.example/scope": f"r43-{role}-public-https-443",
            },
        },
        "spec": {
            "podSelector": {"matchLabels": {
                "app": "coder-workspace",
                "lab.example/managed-by": "lab-runtime",
                "lab.example/workspace-id": workspace,
                "lab.example/owner-id": owner,
            }},
            "policyTypes": ["Egress"],
            "egress": [{
                "to": [{"ipBlock": {"cidr": "0.0.0.0/0", "except": exclusions}}],
                "ports": [{"protocol": "TCP", "port": 443}],
            }],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu-owner", required=True)
    parser.add_argument("--cpu-workspace", required=True)
    parser.add_argument("--gpu-owner", required=True)
    parser.add_argument("--gpu-workspace", required=True)
    parser.add_argument("--exclude-cidr", action="append", default=[])
    parser.add_argument("--write", type=Path)
    args = parser.parse_args()

    try:
        cpu_owner = canonical_uuid(args.cpu_owner, "cpu-owner")
        cpu_workspace = canonical_uuid(args.cpu_workspace, "cpu-workspace")
        gpu_owner = canonical_uuid(args.gpu_owner, "gpu-owner")
        gpu_workspace = canonical_uuid(args.gpu_workspace, "gpu-workspace")
        networks = collapse_addresses(
            IPv4Network(net) for net in (*NON_PUBLIC, *CLUSTER_EXCLUDES, *args.exclude_cidr)
        )
        exclusions = [str(net) for net in networks]
    except (argparse.ArgumentTypeError, ValueError) as error:
        parser.error(str(error))
    if cpu_workspace == gpu_workspace:
        parser.error("CPU and GPU workspace IDs must differ")
    if "0.0.0.0/0" in exclusions:
        parser.error("no public destinations remain")

    document = {
        "apiVersion": "v1",
        "kind": "List",
        "items": [
            policy(cpu_owner, cpu_workspace, "cpu", exclusions),
            policy(gpu_owner, gpu_workspace, "gpu", exclusions),
        ],
    }
    rendered = json.dumps(document, indent=2) + "\n"
    if args.write:
        try:
            with args.write.open("x", encoding="utf-8") as output:
                output.write(rendered)
        except OSError as error:
            parser.error(str(error))
    print(rendered, end="")


if __name__ == "__main__":
    main()

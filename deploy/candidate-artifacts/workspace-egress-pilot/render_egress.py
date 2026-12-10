#!/usr/bin/env python3
"""Render one opt-in public-HTTPS egress NetworkPolicy for the CPU pilot.

Only the exact managed Pods of the target workspace are selected. Existing
DNS/Coder/Home/same-account policies are additive and are not edited.
"""
import argparse
import json
from ipaddress import IPv4Network, collapse_addresses
from uuid import UUID

TARGET_OWNER = "0a985f29-705f-46bb-bf6d-caf0e8915d62"
TARGET_WORKSPACE = "bed3deb4-e618-4b2b-86f4-5e4022e4d9aa"
TARGET_NAMESPACE = "coder-u-" + TARGET_OWNER
POLICY_NAME = "lab-egress-pilot-bed3deb4"

# RFC1918, CGNAT/Tailscale, loopback, link-local/metadata, documentation,
# multicast and reserved space. IPv6 is intentionally not permitted by this
# IPv4 rule; the existing default-deny keeps IPv6 isolated.
NON_PUBLIC = (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
    "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24",
    "192.88.99.0/24", "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24",
    "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
)
# Explicitly name the known cluster/management destinations even though most
# are already covered by NON_PUBLIC; any operator-added CIDR is also excluded.
CLUSTER_EXCLUDES = (
    "10.244.0.0/16", "10.96.0.0/12", "192.168.1.205/32", "169.254.169.254/32",
)


def canonical_uuid(value, label):
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError):
        raise argparse.ArgumentTypeError(f"{label} must be a canonical UUID")
    if parsed.int == 0:
        raise argparse.ArgumentTypeError(f"{label} must be nonzero")
    return str(parsed)


def render(owner, workspace, namespace, extra_excludes):
    if owner != TARGET_OWNER or workspace != TARGET_WORKSPACE or namespace != TARGET_NAMESPACE:
        raise ValueError("only the fixed CPU pilot workspace may be selected")
    exclusions = list(collapse_addresses([
        *(IPv4Network(net) for net in NON_PUBLIC),
        *(IPv4Network(net) for net in CLUSTER_EXCLUDES),
        *(IPv4Network(net) for net in extra_excludes),
    ]))
    if any(net.prefixlen == 0 for net in exclusions):
        raise ValueError("refusing an allow rule with no public destination")
    policy = {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {
            "name": POLICY_NAME,
            "namespace": namespace,
            "labels": {
                "app.kubernetes.io/part-of": "lab-workspace-egress-pilot",
                "lab.example/egress-pilot": "true",
            },
            "annotations": {
                "lab.example/owner-id": owner,
                "lab.example/workspace-id": workspace,
                "lab.example/scope": "cpu-pilot-public-https-443",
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
                "to": [{"ipBlock": {"cidr": "0.0.0.0/0",
                                     "except": [str(net) for net in exclusions]}}],
                "ports": [{"protocol": "TCP", "port": 443}],
            }],
        },
    }
    return policy


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--owner-id", required=True)
    ap.add_argument("--workspace-id", required=True)
    ap.add_argument("--namespace", required=True)
    ap.add_argument("--exclude-cidr", action="append", default=[])
    ap.add_argument("--write", default="")
    ap.add_argument("--apply", action="store_true", help="print the exact kubectl apply command")
    ap.add_argument("--delete", action="store_true", help="print the exact kubectl delete command")
    args = ap.parse_args()
    owner = canonical_uuid(args.owner_id, "owner-id")
    workspace = canonical_uuid(args.workspace_id, "workspace-id")
    if not args.namespace:
        ap.error("namespace is required")
    try:
        policy = render(owner, workspace, args.namespace, args.exclude_cidr)
    except (ValueError, argparse.ArgumentTypeError) as exc:
        ap.error(str(exc))
    text = json.dumps(policy, indent=2) + "\n"
    if args.write:
        with open(args.write, "w", encoding="utf-8") as fh:
            fh.write(text)
    if args.apply:
        print(f"kubectl apply -f {args.write or '-'}")
    if args.delete:
        print(f"kubectl delete -f {args.write or '-'} --ignore-not-found")
    if not args.apply and not args.delete:
        print(text, end="")


if __name__ == "__main__":
    main()

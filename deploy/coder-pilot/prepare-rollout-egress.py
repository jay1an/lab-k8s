"""Render public HTTPS egress for one workspace in the Coder pilot."""

import argparse
from ipaddress import IPv4Network, collapse_addresses
import json
from uuid import UUID

from prepare import WORKSPACES, resource, rule


NON_PUBLIC = (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
    "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24",
    "192.88.99.0/24", "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24",
    "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace-id", required=True, type=UUID)
    parser.add_argument("--exclude-cidr", required=True, action="append", type=IPv4Network)
    options = parser.parse_args()
    if not options.workspace_id.int:
        parser.error("workspace ID must be nonzero")
    exclusions = list(collapse_addresses([
        *(IPv4Network(network) for network in NON_PUBLIC), *options.exclude_cidr,
    ]))
    if any(network.prefixlen == 0 for network in exclusions):
        parser.error("no public destinations remain")

    workspace_id = str(options.workspace_id)
    public = {"ipBlock": {"cidr": "0.0.0.0/0", "except": list(map(str, exclusions))}}
    manifest = resource(
        "networking.k8s.io/v1", "NetworkPolicy", f"rollout-https-{workspace_id}", WORKSPACES,
        spec={
            "podSelector": {"matchLabels": {"app": "coder-workspace", "workspace": workspace_id}},
            "policyTypes": ["Egress"],
            "egress": [rule("to", [public], 443)],
        },
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()

"""Render an authoritative DNS server for the Coder dashboard and preview zone."""

import argparse
from ipaddress import IPv4Address, IPv4Network
import json
import re

from prepare import CONTROL, resource


def render(host, entry, client_networks, image, node_port):
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host):
        raise ValueError("expected an internal Coder DNS hostname")
    if not re.fullmatch(r"registry\.k8s\.io/coredns/coredns:v[0-9.]+(?:@sha256:[0-9a-f]{64})?", image):
        raise ValueError("expected the reviewed CoreDNS image")
    if not 30000 <= node_port <= 32767:
        raise ValueError("DNS port must be in the default Kubernetes NodePort range")
    host_pattern = host.replace(".", "[.]")
    corefile = f"""{host}:1053 {{
    errors
    acl {{
        allow net {' '.join(str(net) for net in client_networks)}
        block
    }}
    template IN A {{
        match ^({host_pattern}|[a-z0-9-]+[.]apps[.]{host_pattern})[.]$
        answer "{{{{ .Name }}}} 30 IN A {entry}"
        fallthrough
    }}
    template IN ANY {{
        match ^({host_pattern}|[a-z0-9-]+[.]apps[.]{host_pattern})[.]$
        rcode NOERROR
        fallthrough
    }}
    template IN ANY {{
        rcode NXDOMAIN
    }}
}}
"""
    name = "coder-preview-dns"
    labels = {"app": name}
    return [
        resource("v1", "ConfigMap", name, CONTROL, data={"Corefile": corefile}),
        resource("apps/v1", "Deployment", name, CONTROL, spec={
            "replicas": 1, "selector": {"matchLabels": labels},
            "template": {"metadata": {"labels": labels}, "spec": {
                "nodeSelector": {"lab.example/role": "management", "kubernetes.io/arch": "amd64"},
                "tolerations": [{"key": "node-role.kubernetes.io/control-plane", "operator": "Exists", "effect": "NoSchedule"}],
                "automountServiceAccountToken": False,
                "securityContext": {"runAsNonRoot": True, "runAsUser": 65532, "seccompProfile": {"type": "RuntimeDefault"}},
                "containers": [{
                    "name": "coredns", "image": image, "imagePullPolicy": "Never",
                    "args": ["-conf", "/etc/coredns/Corefile"],
                    "readinessProbe": {"tcpSocket": {"port": 1053}},
                    "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                        "capabilities": {"drop": ["ALL"], "add": ["NET_BIND_SERVICE"]}},
                    "resources": {"requests": {"cpu": "20m", "memory": "16Mi"}, "limits": {"cpu": "200m", "memory": "64Mi"}},
                    "volumeMounts": [{"name": "config", "mountPath": "/etc/coredns", "readOnly": True}],
                }],
                "volumes": [{"name": "config", "configMap": {"name": name}}],
            }},
        }),
        resource("v1", "Service", name, CONTROL, spec={
            "type": "NodePort", "externalTrafficPolicy": "Local", "selector": labels,
            "ports": [{"name": protocol.lower(), "port": 53, "protocol": protocol, "targetPort": 1053, "nodePort": node_port}
                      for protocol in ("UDP", "TCP")],
        }),
        resource("networking.k8s.io/v1", "NetworkPolicy", name, CONTROL, spec={
            "podSelector": {"matchLabels": labels}, "policyTypes": ["Ingress", "Egress"], "egress": [],
            "ingress": [{"from": [{"ipBlock": {"cidr": str(net)}} for net in client_networks],
                         "ports": [{"port": 1053, "protocol": protocol} for protocol in ("UDP", "TCP")]}],
        }),
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--entry-ip", type=IPv4Address, required=True)
    parser.add_argument("--client-network", type=IPv4Network, action="append", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--node-port", type=int, required=True)
    args = parser.parse_args()
    print(json.dumps({"apiVersion": "v1", "kind": "List", "items": render(
        args.host, args.entry_ip, args.client_network, args.image, args.node_port)}, indent=2))

"""Render read-only node telemetry collectors for reviewed node inventories."""
import argparse
import json
from pathlib import Path
import re

NAMESPACE = "lab-coder-telemetry"
LABELS = {"app": "coder-node-telemetry"}


def obj(api, kind, name, *, namespace=NAMESPACE, **fields):
    return {
        "apiVersion": api,
        "kind": kind,
        "metadata": {"name": name, **({"namespace": namespace} if namespace else {})},
        **fields,
    }


def render(nodes, api_destinations):
    if not nodes or len(nodes) > 32:
        raise ValueError("expected 1–32 reviewed nodes")
    from ipaddress import IPv4Address
    egress = [
        {"to": [{"ipBlock": {"cidr": f"{IPv4Address(destination['ip'])}/32"}}],
         "ports": [{"protocol": "TCP", "port": destination["port"]}]}
        for destination in api_destinations
        if isinstance(destination["port"], int) and 1 <= destination["port"] <= 65535
    ]
    if not egress or len(egress) != len(api_destinations):
        raise ValueError("expected approved API addresses and TCP ports")
    objects = [obj("v1", "Namespace", NAMESPACE, namespace=None)]
    objects.extend([
        obj("networking.k8s.io/v1", "NetworkPolicy", "collectors",
            spec={"podSelector": {"matchLabels": LABELS}, "policyTypes": ["Ingress", "Egress"],
                  "ingress": [], "egress": egress}),
        obj("rbac.authorization.k8s.io/v1", "Role", "coder-read-telemetry",
            rules=[{"apiGroups": [""], "resources": ["configmaps"], "verbs": ["list"]}]),
        obj("rbac.authorization.k8s.io/v1", "RoleBinding", "coder-read-telemetry",
            roleRef={"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "coder-read-telemetry"},
            subjects=[{"kind": "ServiceAccount", "name": "coder", "namespace": "lab-coder-pilot"}]),
    ])
    seen = set()
    for node in nodes:
        name, image = node["name"], node["image"]
        if (name in seen or not re.fullmatch(r"[a-z0-9]([-a-z0-9]*[a-z0-9])?", name)
                or not re.fullmatch(r"[a-z0-9./_-]+@sha256:[a-f0-9]{64}", image)):
            raise ValueError("expected unique node names and pinned images")
        if any(node[k] not in {"SSD", "HDD"} for k in ("system", "data")) or not isinstance(node["gpu"], bool):
            raise ValueError("expected reviewed disk media and GPU availability")
        seen.add(name)
        config = obj("v1", "ConfigMap", name, data={})
        config["metadata"]["labels"] = LABELS
        objects.extend([
            config,
            obj("v1", "ServiceAccount", name),
            obj("rbac.authorization.k8s.io/v1", "Role", name,
                rules=[{"apiGroups": [""], "resources": ["configmaps"], "resourceNames": [name], "verbs": ["patch"]}]),
            obj("rbac.authorization.k8s.io/v1", "RoleBinding", name,
                roleRef={"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": name},
                subjects=[{"kind": "ServiceAccount", "name": name, "namespace": NAMESPACE}]),
        ])
        labels = {**LABELS, "node": name}
        volumes = [
            {"name": "runtime", "emptyDir": {"sizeLimit": "32Mi"}},
            {"name": "nodefs", "hostPath": {"path": "/var/lib/kubelet/pod-resources", "type": "Directory"}},
            {"name": "datafs", "hostPath": {"path": "/data/lost+found", "type": "Directory"}},
        ]
        container = {
            "name": "collector", "image": image, "imagePullPolicy": "Never",
            "command": ["/bin/sh", "-ec", "while [ ! -x /runtime/collector ]; do sleep 2; done; exec /runtime/collector"],
            "securityContext": {"runAsUser": 0, "runAsGroup": 0, "readOnlyRootFilesystem": True,
                                "allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
            "resources": {"requests": {"cpu": "10m", "memory": "24Mi"}, "limits": {"cpu": "250m", "memory": "96Mi"}},
            "volumeMounts": [{"name": v["name"], "mountPath": "/" + v["name"], "readOnly": v["name"] != "runtime"} for v in volumes],
            "env": [{"name": k, "value": v} for k, v in {
                "NODE_NAME": name, "SYSTEM_MEDIUM": node["system"], "DATA_MEDIUM": node["data"],
                "GPU_ENABLED": "1" if node["gpu"] else "0",
            }.items()],
        }
        if node["gpu"]:
            container["env"].extend([
                {"name": "NVIDIA_VISIBLE_DEVICES", "value": "all"},
                {"name": "NVIDIA_DRIVER_CAPABILITIES", "value": "utility"},
            ])
        spec = {
            "serviceAccountName": name, "nodeSelector": {"kubernetes.io/hostname": name, "kubernetes.io/arch": "amd64"},
            "securityContext": {"seccompProfile": {"type": "RuntimeDefault"}},
            "tolerations": [{"key": "node-role.kubernetes.io/control-plane", "operator": "Exists", "effect": "NoSchedule"}],
            "containers": [container], "volumes": volumes,
        }
        if node["gpu"]:
            spec["runtimeClassName"] = "nvidia"
        objects.append(obj("apps/v1", "Deployment", name, spec={
            "replicas": 1, "strategy": {"type": "Recreate"}, "selector": {"matchLabels": labels},
            "template": {"metadata": {"labels": labels}, "spec": spec},
        }))
    return {"apiVersion": "v1", "kind": "List", "items": objects}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    args = parser.parse_args()
    inventory = json.loads(args.inventory.read_text())
    print(json.dumps(render(inventory["nodes"], inventory["api_destinations"]), indent=2))

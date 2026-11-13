"""Render an isolated, disposable Coder v2.38.7 Kubernetes pilot."""

import argparse
import base64
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import secrets
import subprocess


CONTROL = "lab-coder-pilot"
WORKSPACES = "lab-coder-pilot-ws"
HOST = f"coder.{CONTROL}.svc.cluster.local"
PORT = 18443
CODER_IMAGE = "ghcr.io/coder/coder@sha256:16d20b8bdda73cda5eb5f00d3992dc1a18f797f41422099761a798756dfdcc74"
POSTGRES_IMAGE = "public.ecr.aws/docker/library/postgres@sha256:e3d24f6906d0760bf4da0dae872415391ededefad23fd471c47dc53b0ddf3c42"


def resource(api, kind, name, namespace=None, **fields):
    metadata = {"name": name, "labels": {"app.kubernetes.io/part-of": "lab-coder-pilot"}}
    if namespace:
        metadata["namespace"] = namespace
    return {"apiVersion": api, "kind": kind, "metadata": metadata, **fields}


def namespace(name):
    item = resource("v1", "Namespace", name)
    item["metadata"]["labels"]["pod-security.kubernetes.io/enforce"] = "restricted"
    return item


def env(name, value=None, *, key=None):
    if key is None:
        return {"name": name, "value": value}
    return {"name": name, "valueFrom": {"secretKeyRef": {"name": "postgres-auth", "key": key}}}


def mount(name, path, read_only=False):
    return {"name": name, "mountPath": path, "readOnly": read_only}


def volume(name, size):
    return {"name": name, "emptyDir": {"sizeLimit": size}}


def deployment(name, image, uid, variables, volumes, mounts, readiness):
    spec = {
        "nodeSelector": {"lab.example/role": "management", "kubernetes.io/arch": "amd64"},
        "tolerations": [{"key": "node-role.kubernetes.io/control-plane", "operator": "Exists", "effect": "NoSchedule"}],
        "automountServiceAccountToken": name == "coder",
        "serviceAccountName": "coder" if name == "coder" else "default",
        "securityContext": {"runAsNonRoot": True, "fsGroup": uid, "seccompProfile": {"type": "RuntimeDefault"}},
        "volumes": volumes,
        "containers": [{
            "name": name,
            "image": image,
            "imagePullPolicy": "IfNotPresent",
            "env": variables,
            "securityContext": {
                "runAsUser": uid, "runAsGroup": uid, "readOnlyRootFilesystem": True,
                "allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]},
            },
            "resources": {
                "requests": {"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "256Mi"},
                "limits": {"cpu": "1", "memory": "1Gi", "ephemeral-storage": "3Gi"},
            },
            "volumeMounts": mounts,
            "readinessProbe": {**readiness, "periodSeconds": 5},
        }],
    }
    selector = {"app": name}
    return resource("apps/v1", "Deployment", name, CONTROL, spec={
        "replicas": 1, "strategy": {"type": "Recreate"},
        "selector": {"matchLabels": selector},
        "template": {"metadata": {"labels": selector}, "spec": spec},
    })


def service(name, port):
    return resource("v1", "Service", name, CONTROL, spec={
        "selector": {"app": name}, "ports": [{"port": port, "targetPort": port}],
    })


def peer(namespace_name, labels=None):
    result = {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": namespace_name}}}
    if labels:
        result["podSelector"] = {"matchLabels": labels}
    return result


def destination(ip):
    return {"ipBlock": {"cidr": f"{ip}/32"}}


def rule(direction, peers, port, protocol="TCP"):
    return {direction: peers, "ports": [{"port": port, "protocol": protocol}]}


def policy(name, namespace_name, labels, ingress, egress):
    return resource("networking.k8s.io/v1", "NetworkPolicy", name, namespace_name, spec={
        "podSelector": {"matchLabels": labels}, "policyTypes": ["Ingress", "Egress"],
        "ingress": ingress, "egress": egress,
    })


def tls_files(output):
    ca, ca_key = output / "ca.pem", output / "ca.key"
    cert, key, csr = (output / name for name in ("server.pem", "server.key", "server.csr"))
    extensions = output / "server.ext"
    extensions.write_text(
        f"subjectAltName=DNS:{HOST},DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\n",
        encoding="utf-8",
    )
    commands = [
        ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "14",
         "-subj", "/CN=Lab Coder Pilot CA", "-addext", "basicConstraints=critical,CA:TRUE",
         "-keyout", ca_key, "-out", ca],
        ["req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", f"/CN={HOST}",
         "-keyout", key, "-out", csr],
        ["x509", "-req", "-in", csr, "-CA", ca, "-CAkey", ca_key, "-CAcreateserial",
         "-days", "14", "-extfile", extensions, "-out", cert],
    ]
    for command in commands:
        subprocess.run(["openssl", *command], check=True, capture_output=True)
    subprocess.run(["openssl", "verify", "-CAfile", ca, cert], check=True)
    return ca, cert, key


def manifests(api_service, api_endpoint, ca, cert, key):
    password = secrets.token_urlsafe(36)
    postgres = deployment("postgres", POSTGRES_IMAGE, 999, [
        env("POSTGRES_USER", "coder"), env("POSTGRES_DB", "coder"),
        env("POSTGRES_PASSWORD", key="password"), env("PGDATA", "/var/lib/postgresql/18/docker"),
    ], [volume("data", "2Gi"), volume("socket", "32Mi"), volume("tmp", "64Mi")], [
        mount("data", "/var/lib/postgresql"), mount("socket", "/var/run/postgresql"), mount("tmp", "/tmp"),
    ], {"exec": {"command": ["pg_isready", "-h", "127.0.0.1", "-U", "coder", "-d", "coder"]}})

    coder = deployment("coder", CODER_IMAGE, 1000, [
        env("CODER_ACCESS_URL", f"https://{HOST}:{PORT}"), env("CODER_HTTP_ADDRESS", "127.0.0.1:3000"),
        env("CODER_TLS_ENABLE", "true"), env("CODER_TLS_ADDRESS", f"0.0.0.0:{PORT}"),
        env("CODER_TLS_CERT_FILE", "/etc/coder-tls/tls.crt"), env("CODER_TLS_KEY_FILE", "/etc/coder-tls/tls.key"),
        env("CODER_PG_CONNECTION_URL", key="url"), env("CODER_TELEMETRY_ENABLE", "false"),
        env("CODER_OAUTH2_GITHUB_DEFAULT_PROVIDER_ENABLE", "false"),
        env("CODER_DERP_SERVER_STUN_ADDRESSES", "disable"), env("CODER_BLOCK_DIRECT", "true"),
        env("HOME", "/var/lib/coder"), env("XDG_CACHE_HOME", "/var/lib/coder/cache"),
        env("XDG_CONFIG_HOME", "/var/lib/coder/config"), env("LAB_CODER_EXECUTABLE", "/opt/coder"),
    ], [volume("state", "2Gi"), volume("tmp", "1Gi"), {"name": "tls", "secret": {"secretName": "coder-tls"}}], [
        mount("state", "/var/lib/coder"), mount("tmp", "/tmp"), mount("tls", "/etc/coder-tls", True),
    ], {"httpGet": {"scheme": "HTTPS", "path": "/healthz", "port": PORT}})
    coder["spec"]["template"]["spec"]["containers"][0]["args"] = [
        "server", "--external-auth-github-default-provider-enable=false",
    ]

    dns = peer("kube-system", {"k8s-app": "kube-dns"})
    coder_peer = peer(CONTROL, {"app": "coder"})
    postgres_peer = peer(CONTROL, {"app": "postgres"})
    workspace_peer = peer(WORKSPACES)
    # Provider installation uses public HTTPS. Lab and reserved networks use separate rules.
    public = {"ipBlock": {"cidr": "0.0.0.0/0", "except": [
        "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
        "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16", "224.0.0.0/3",
    ]}}
    dns_egress = [rule("to", [dns], 53, protocol) for protocol in ("UDP", "TCP")]
    return [
        resource("v1", "Secret", "postgres-auth", CONTROL, stringData={
            "password": password,
            "url": f"postgres://coder:{password}@postgres.{CONTROL}.svc.cluster.local:5432/coder?sslmode=disable",
        }),
        resource("v1", "Secret", "coder-tls", CONTROL, type="kubernetes.io/tls", data={
            "tls.crt": base64.b64encode(cert.read_bytes()).decode(),
            "tls.key": base64.b64encode(key.read_bytes()).decode(),
        }),
        resource("v1", "ConfigMap", "coder-ca", WORKSPACES, data={"ca.pem": ca.read_text()}),
        resource("v1", "ServiceAccount", "coder", CONTROL),
        resource("rbac.authorization.k8s.io/v1", "Role", "coder-workspaces", WORKSPACES, rules=[{
            "apiGroups": ["apps"], "resources": ["deployments"],
            "verbs": ["get", "list", "watch", "create", "update", "patch", "delete"],
        }, {
            "apiGroups": [""], "resources": ["services"],
            "verbs": ["get", "list", "watch", "create", "update", "patch", "delete"],
        }]),
        resource("rbac.authorization.k8s.io/v1", "RoleBinding", "coder-workspaces", WORKSPACES,
                 roleRef={"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "coder-workspaces"},
                 subjects=[{"kind": "ServiceAccount", "name": "coder", "namespace": CONTROL}]),
        policy("default-deny", CONTROL, {}, [], []),
        policy("default-deny", WORKSPACES, {}, [], []),
        policy("postgres", CONTROL, {"app": "postgres"}, [rule("from", [coder_peer], 5432)], []),
        policy("coder", CONTROL, {"app": "coder"}, [rule("from", [workspace_peer], PORT)], [
            *dns_egress, rule("to", [postgres_peer], 5432), rule("to", [destination(api_service)], 443),
            rule("to", [destination(api_endpoint)], 6443), rule("to", [public], 443),
        ]),
        policy("agent", WORKSPACES, {"app": "coder-workspace"}, [], [
            *dns_egress, rule("to", [coder_peer], PORT),
        ]),
        service("postgres", 5432), service("coder", PORT), postgres, coder,
    ]


def cached_base_deployment(coder):
    """Use the checked Coder and Terraform executables on a cached non-root base."""
    deployment_spec = coder["spec"]
    deployment_spec["strategy"] = {
        "type": "RollingUpdate", "rollingUpdate": {"maxUnavailable": 0, "maxSurge": 1},
    }
    container = deployment_spec["template"]["spec"]["containers"][0]
    directory = "/var/lib/coder/pilot-bin"
    container["image"] = POSTGRES_IMAGE
    container["imagePullPolicy"] = "Never"
    container["workingDir"] = "/var/lib/coder"
    container.pop("args", None)
    executable = next(value for value in container["env"] if value["name"] == "LAB_CODER_EXECUTABLE")
    executable["value"] = f"{directory}/coder"
    container["command"] = [
        "/bin/sh", "-ec",
        f'while [ ! -f "{directory}/ready" ]; do sleep 2; done\n'
        f'export PATH="{directory}:$PATH"\n'
        'exec "$LAB_CODER_EXECUTABLE" server --external-auth-github-default-provider-enable=false',
    ]
    return {"spec": deployment_spec}


def write_list(path, items):
    path.write_text(json.dumps({"apiVersion": "v1", "kind": "List", "items": items}, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--api-service", type=IPv4Address, required=True)
    parser.add_argument("--api-endpoint", type=IPv4Address, required=True)
    options = parser.parse_args()
    os.umask(0o077)
    options.output.mkdir(mode=0o700)
    ca, cert, key = tls_files(options.output)
    write_list(options.output / "namespaces.json", [namespace(CONTROL), namespace(WORKSPACES)])
    items = manifests(options.api_service, options.api_endpoint, ca, cert, key)
    write_list(options.output / "pilot.json", items)
    coder = next(item for item in items if item["kind"] == "Deployment" and item["metadata"]["name"] == "coder")
    (options.output / "cached-base-patch.json").write_text(json.dumps(cached_base_deployment(coder)) + "\n")


if __name__ == "__main__":
    main()

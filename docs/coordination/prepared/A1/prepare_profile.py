#!/usr/bin/env python3
"""Prepare the site-specific A1 profile locally. Never invokes kubectl or sudo.

Source Deployments remain worker-owned. This profile only supplies the accepted
images, site addresses, explicit secret references, scheduling and network rules.
Dynamic Coder RO credentials and UUIDs are deliberately absent until bootstrap.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import secrets
import string
from urllib.parse import quote

import yaml

ROOT = Path(__file__).resolve().parents[4]
HOST = "10.0.0.179"
CODER = "https://coder-candidate.lab.internal"
ISSUER = "https://idp-candidate.lab.internal/realms/lab-candidate"
NS = ["lab-idp-candidate", "lab-policy", "lab-portal-candidate", "lab-resources"]


def read(path):
    return [d for d in yaml.safe_load_all((ROOT / path).read_text()) if d]


def pick(docs, kind, name=None):
    return next(copy.deepcopy(d) for d in docs if d["kind"] == kind and
                (name is None or d["metadata"]["name"] == name))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(data)


def obj(kind, name, namespace=None, **extra):
    meta = {"name": name, "labels": {"lab.example/release": "candidate-a1"}}
    if namespace:
        meta["namespace"] = namespace
    return {"apiVersion": "v1", "kind": kind, "metadata": meta, **extra}


def sec(name, ns, data):
    return obj("Secret", name, ns, type="Opaque", stringData=data)


def ref(name, key):
    return {"valueFrom": {"secretKeyRef": {"name": name, "key": key}}}


def dburl(role):
    return (f"postgres://{quote(role['username'], safe='')}:{quote(role['password'], safe='')}"
            f"@postgres.lab-candidate-r8.svc.cluster.local:5432/{role['database']}?sslmode=disable")


def place(d):
    p = d["spec"]["template"]["spec"]
    d["spec"]["replicas"] = 1
    p["nodeSelector"] = {"kubernetes.io/hostname": "lab-control-01"}
    p["tolerations"] = [{"key": "node-role.kubernetes.io/control-plane", "operator": "Exists", "effect": "NoSchedule"}]
    return d


def nspeer(ns, app=None):
    p = {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": ns}}}
    if app:
        p["podSelector"] = {"matchLabels": {"app.kubernetes.io/name": app}}
    return p


def rule(peers, port, direction="to"):
    return {direction: peers, "ports": [{"protocol": "TCP", "port": port}]}


def network(name, namespace, selector, ingress, egress=None):
    return {"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
            "metadata": {"name": name, "namespace": namespace},
            "spec": {"podSelector": {"matchLabels": selector},
                     "policyTypes": ["Ingress"] + (["Egress"] if egress is not None else []),
                     "ingress": ingress, **({"egress": egress} if egress is not None else {})}}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    out = args.out.resolve()
    # Preparation is intentionally one-shot: credentials and signed certificates
    # from a previous attempt must not be silently regenerated.
    if (out / "PLAN.json").exists() or (out / "private/a1-inputs.json").exists():
        raise SystemExit("profile already prepared; refusing to overwrite")
    addresses = json.loads((out / "evidence/planned-service-addresses.json").read_text())
    roles = json.loads(Path("/home/jay1an/coder/target-r11/foundation-a0-v2/private/database-credentials.json").read_text())["roles"]
    accepted = json.loads(Path("/home/jay1an/coder/target-r11/keycloak-20261117T050029Z/image-provenance.json").read_text())["images"]
    images = {name: next(k for k in accepted if k.startswith("localhost/" + name + "@"))
              for name in ("lab-policy", "lab-resources", "lab-portal", "lab-keycloak")}
    secret = lambda: secrets.token_urlsafe(40)
    private = {"idp_admin_username": "candidate-bootstrap", "idp_admin_password": secret(),
               "coder_owner_username": "candidate-maintenance", "coder_owner_email": "candidate-maintenance@users.coder.invalid",
               "coder_owner_password": secret(), "client_secret": secret(), "csrf": secret(),
               "tokens": {k: secret() for k in ("runtime", "storage", "provisioner", "resources")},
               "passwords": {k: "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(5))
                             for k in ("member", "admin")}}
    write(out / "private/a1-inputs.json", json.dumps(private, indent=2) + "\n")
    namespaces = [obj("Namespace", n) for n in NS]
    for d in namespaces:
        d["metadata"]["labels"].update({"pod-security.kubernetes.io/enforce": "restricted"})
    static_secrets = [
        sec("lab-idp-db", NS[0], {k: roles["keycloak"][k] for k in ("username", "password")}),
        sec("lab-idp-admin", NS[0], {"username": private["idp_admin_username"], "password": private["idp_admin_password"]}),
        sec("coder-secrets", "lab-coder-official", {"postgres-url": dburl(roles["coder"]), "policy-provisioner-token": private["tokens"]["provisioner"]}),
        sec("lab-coder-oidc", "lab-coder-official", {"client_secret": private["client_secret"]}),
        sec("lab-policy-db", "lab-policy", {"url": dburl(roles["policy"])}),
        sec("lab-policy-csrf", "lab-policy", {"key": private["csrf"]}),
        sec("lab-policy-tokens", "lab-policy", {k: private["tokens"][k] for k in ("runtime", "storage", "provisioner")}),
        *[sec("lab-resources-read", n, {"token": private["tokens"]["resources"]}) for n in ("lab-policy", "lab-resources")],
    ]
    gateway = [{"ipBlock": {"cidr": HOST + "/32"}}]
    dns = {"to": [nspeer("kube-system")], "ports": [{"protocol": p, "port": 53} for p in ("UDP", "TCP")]}
    pg = rule([nspeer("lab-candidate-r8", "postgres")], 5432)
    api = [rule([{"ipBlock": {"cidr": "172.21.0.1/32"}}], 443), rule(gateway, 6443)]
    # IdP: TLS terminates at the actual host gateway; 9000 is not public.
    kd = read("deploy/candidate-config/identity/keycloak.yaml")
    keycloak = place(pick(kd, "Deployment"))
    kp = keycloak["spec"]["template"]["spec"]
    kp["automountServiceAccountToken"] = False
    kp["securityContext"].update(runAsUser=1000, runAsGroup=0, fsGroup=1000)
    kc = kp["containers"][0]
    kc["imagePullPolicy"] = "IfNotPresent"
    kc["env"].append({"name": "JAVA_OPTS_APPEND", "value": "-Xms64m -Xmx512m"})
    kc["resources"] = {"requests": {"cpu": "250m", "memory": "512Mi"}, "limits": {"cpu": "2", "memory": "1Gi"}}
    kc["startupProbe"] = {"httpGet": {"path": "/health/ready", "port": "management"}, "periodSeconds": 5, "failureThreshold": 60}
    kc["volumeMounts"] = [v for v in kc["volumeMounts"] if v["name"] != "tls"]
    kp["volumes"] = [v for v in kp["volumes"] if v["name"] != "tls"]
    for v in kp["volumes"]:
        v["emptyDir"]["sizeLimit"] = "256Mi"
    ks = pick(kd, "Service")
    ks["spec"]["clusterIP"] = addresses["keycloak"]
    idpnet = network("keycloak", NS[0], {"app.kubernetes.io/name": "keycloak"},
                     [rule(gateway + [nspeer("lab-coder-official")], 8080, "from")], [dns, pg])
    # Coder uses the original image CA roots plus this candidate's public root.
    coder = place(read("deploy/coder-candidate/deployment.yaml")[0])
    cp = coder["spec"]["template"]["spec"]
    cc = cp["containers"][0]
    cc["image"] = "ghcr.io/coder/coder@sha256:16d20b8bdda73cda5eb5f00d3992dc1a18f797f41422099761a798756dfdcc74"
    # The official OCI entrypoint is ['/opt/coder', 'server']. Kubernetes args
    # would otherwise produce `coder server server ...` with our explicit args.
    cc["command"] = ["/opt/coder"]
    cp["hostAliases"] = [{"ip": HOST, "hostnames": ["idp-candidate.lab.internal", "coder-candidate.lab.internal"]}]
    cp["volumes"][0]["persistentVolumeClaim"]["claimName"] = "lab-platform-runtime"
    cp["volumes"].append({"name": "candidate-ca", "configMap": {"name": "candidate-ca"}})
    cc["env"].append({"name": "SSL_CERT_FILE", "value": "/etc/lab-candidate/ca-bundle.pem"})
    cc["volumeMounts"].append({"name": "candidate-ca", "mountPath": "/etc/lab-candidate", "readOnly": True})
    finalargs = read("deploy/candidate-config/identity/coder-oidc-only.patch.yaml")[0]["spec"]["template"]["spec"]["containers"][0]["args"]
    cc["args"] = finalargs
    bootstrap = copy.deepcopy(coder)
    bootstrap["spec"]["template"]["spec"]["containers"][0]["args"] = [a for a in finalargs if a != "--disable-password-auth"]
    cm = read("deploy/coder-candidate/configmap.yaml")[0]
    replacements = {"__CODER_ACCESS_URL__": CODER, "__CODER_WILDCARD_HOSTNAME__": "*.apps.coder-candidate.lab.internal",
                    "__LAB_POLICY_INTERNAL_URL__": "http://lab-policy-internal.lab-policy.svc.cluster.local:8100"}
    cm["data"] = {k: replacements.get(v, v) for k, v in cm["data"].items()}
    ca = obj("ConfigMap", "candidate-ca", "lab-coder-official", data={"ca-bundle.pem": (out / "private/coder-system-plus-candidate-ca.pem").read_text()})
    cs = read("deploy/coder-candidate/service.yaml")[0]
    cs["spec"]["clusterIP"] = addresses["coder"]
    codernet = network("coder", "lab-coder-official", {"app": "coder"},
                       [rule(gateway + [nspeer("lab-policy")], 3000, "from")],
                       [dns, pg, rule(gateway, 443), rule([nspeer("lab-policy")], 8100), *api])
    # Policy references real bootstrap outputs, never placeholder UUID/token.
    pd = read("services/lab-policy/deploy/lab-policy.yaml")
    policy = place(pick(pd, "Deployment"))
    pc = policy["spec"]["template"]["spec"]["containers"][0]
    pc["image"] = images["lab-policy"]
    pc["env"].append({"name": "LAB_POLICY_BOOTSTRAP_ADMIN", **ref("lab-policy-bootstrap", "admin_uuid")})
    ps = [d for d in pd if d["kind"] == "Service"]
    for d in ps:
        d["spec"]["type"] = "ClusterIP"
        for port in d["spec"]["ports"]:
            port.pop("nodePort", None)
        if d["metadata"]["name"] == "lab-policy-public":
            d["spec"]["clusterIP"] = addresses["policy"]
    policynet = network("lab-policy", "lab-policy", {"app.kubernetes.io/name": "lab-policy"},
                        [rule(gateway, 8099, "from"), rule([nspeer("lab-coder-official"), nspeer("lab-runtime-system")], 8100, "from")],
                        [dns, pg, rule([nspeer("lab-coder-official")], 3000), rule([nspeer("lab-resources")], 18710)])
    # Chinese production portal: public logout metadata is one readonly file.
    portal = place(read("deploy/lab-portal-candidate/k8s/deployment.yaml")[0])
    pp = portal["spec"]["template"]["spec"]
    pp["containers"][0]["image"] = images["lab-portal"]
    pp["containers"][0]["volumeMounts"].append({"name": "portal-identity", "mountPath": "/usr/share/nginx/html/identity-config.json", "subPath": "identity-config.json", "readOnly": True})
    pp["volumes"].append({"name": "portal-identity", "configMap": {"name": "lab-portal-identity"}})
    portalcm = yaml.safe_load(Path("/home/jay1an/coder/target-r9e/release-20261116T141825/deploy/portal-identity.yaml").read_text())
    portalsvc = read("deploy/lab-portal-candidate/k8s/service.yaml")[0]
    portalsvc["spec"]["clusterIP"] = addresses["portal"]
    portalnet = network("lab-portal-candidate", "lab-portal-candidate", {"app.kubernetes.io/name": "lab-portal-candidate"}, [rule(gateway, 8080, "from")], [])
    # Cluster resources reader has no write verbs; no old telemetry objects touched.
    rd = [d for d in read("deploy/lab-resources/lab-resources.yaml") if d["kind"] not in ("Namespace", "NetworkPolicy")]
    for d in rd:
        if d["metadata"].get("namespace") == "lab-coder-telemetry":
            d["metadata"]["namespace"] = "lab-resources"
        if d["kind"] == "Deployment":
            place(d)
            rc = d["spec"]["template"]["spec"]["containers"][0]
            rc["image"] = images["lab-resources"]
            next(e for e in rc["env"] if e["name"] == "LAB_RESOURCES_TELEMETRY_NAMESPACE")["value"] = "lab-resources"
        if d["kind"] == "Service":
            d["spec"]["clusterIP"] = addresses["resources"]
            d["spec"]["ports"][0]["port"] = 18710
    resourcesnet = network("lab-resources", "lab-resources", {"app.kubernetes.io/name": "lab-resources"}, [rule([nspeer("lab-policy")], 18710, "from")], [dns, *api])
    bundles = {"00-namespaces.yaml": namespaces,
               "10-idp.yaml": [ks, idpnet, keycloak],
               "20-coder-base.yaml": [*read("deploy/coder-candidate/serviceaccount.yaml"), cm, ca, cs, codernet],
               "21-coder-bootstrap-private.yaml": [bootstrap], "22-coder-oidc-only.yaml": [coder],
               "30-policy.yaml": [*ps, policynet, policy],
               "40-resources.yaml": [*rd, resourcesnet],
               "50-portal.yaml": [portalcm, portalsvc, portalnet, portal]}
    for name, docs in bundles.items():
        write(out / "manifests" / name, yaml.safe_dump_all(docs, sort_keys=False, allow_unicode=True))
    write(out / "private/static-secrets.yaml", yaml.safe_dump_all(static_secrets, sort_keys=False))
    cfg = yaml.safe_load((ROOT / "deploy/candidate-config/cluster-candidate.example.yaml").read_text())
    # Initial subjects get no compute entitlement; A2 will provide real Homes.
    for ident in cfg["identities"]:
        ident["quotas"] = {"cpu_millicores": 0, "memory_bytes": 0, "workspaces": 0}
    cfg["templates"] = {}
    write(out / "cluster-inputs.yaml", yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    inventory = [{"file": name, "kind": d["kind"], "namespace": d["metadata"].get("namespace"), "name": d["metadata"]["name"]}
                 for name, docs in bundles.items() for d in docs]
    write(out / "OBJECTS.json", json.dumps(inventory, indent=2) + "\n")
    imports = {k: v for k, v in accepted.items() if k in images.values()}
    write(out / "image-imports.json", json.dumps(imports, indent=2) + "\n")
    plan = {"phase": "A1", "prepared_only": True, "cluster_write": False, "gateway_write": False,
            "namespaces_new": NS, "addresses": addresses, "replicas": 1, "node": "lab-control-01",
            "unique_static_objects": len({(x['kind'], x['namespace'], x['name']) for x in inventory}),
            "static_secret_objects": len(static_secrets), "dynamic_secrets_pending": ["lab-policy-coder-read/token", "lab-policy-bootstrap/admin_uuid"],
            "images": images, "gateway_base_sha256": "6516d3e7be020c340cb627fc2860f8fe2bd2fc2dfe88c0c316ca742988500566",
            "gateway_base_release": "/opt/lab-portal/releases/coder-web-bae4ce749ec9cd7a",
            "gateway_new_release": "/opt/lab-portal/releases/lab-candidate-a1-68d115ec",
            "gateway_unit": "lab-portal-gateway.service", "gateway_restart_required": True,
            "cluster_bootstrap_pending": True, "templates_published": False, "workspaces_created": False,
            "excluded": ["Home/NFS/quota", "Runtime/admission", "CPU/GPU workspace", "legacy accounts/data", "old telemetry restart"]}
    write(out / "PLAN.json", json.dumps(plan, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"prepared": str(out), "static_objects": plan["unique_static_objects"], "private_secrets": len(static_secrets), "cluster_write": False}))


if __name__ == "__main__":
    main()

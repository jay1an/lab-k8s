#!/usr/bin/env python3
"""Project the existing public candidate CA into only the two pilot namespaces."""
import json
import subprocess

from common import ROOT, BUNDLE, kubeops, save


def main():
    plan = json.loads((BUNDLE / "PLAN.json").read_text())
    ready = json.loads((BUNDLE / "evidence/homes-ready.json").read_text())
    if not plan.get("authorization"):
        raise ValueError("existing pilot authorization is required")
    ca = (ROOT / "docs/coordination/executed/A1/candidate-ca.crt").read_text()
    if "-----BEGIN CERTIFICATE-----" not in ca or "PRIVATE KEY" in ca:
        raise ValueError("only the existing public CA certificate may be projected")
    results = []
    for home in ready["homes"]:
        owner = home["owner"]
        if owner not in plan["new_coder_uuids"]:
            raise ValueError("unexpected namespace owner")
        ns = "coder-u-" + owner
        current = kubeops.kube(["-n", ns, "get", "configmap", "lab-coder-ca", "--ignore-not-found", "-o", "json"])
        data = {"ca.pem": ca}
        if current.strip():
            if json.loads(current).get("data") != data:
                raise ValueError("existing CA ConfigMap differs; do not replace it")
        else:
            obj = {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {
                "namespace": ns, "name": "lab-coder-ca", "labels": {"lab.example/owner-id": owner}},
                "data": data}
            subprocess.run(["kubectl", "--request-timeout=12s", "create", "-f", "-"],
                input=json.dumps(obj), env=kubeops.ENV, text=True, capture_output=True, check=True, timeout=25)
        results.append({"namespace": ns, "name": "lab-coder-ca", "existing_public_ca": True})
    save("workspace-ca-projected", {"configmaps": results, "private_keys": False})
    print("existing public CA projected to the two approved pilot namespaces", flush=True)


if __name__ == "__main__":
    main()

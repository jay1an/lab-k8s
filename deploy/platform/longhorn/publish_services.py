#!/usr/bin/env python3
"""Publish the reviewed three-service update; default checks without mutations."""
import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import urllib.request

ENV = os.environ.copy()
for key in ("NO_PROXY", "no_proxy"):
    ENV[key] = ENV.get(key, "") + ",lab-k8s-api"


def kube(args, *, body=None, sensitive=False, timeout=30):
    result = subprocess.run(["kubectl", "--request-timeout=12s", *args], env=ENV,
                            input=json.dumps(body) if body is not None else None,
                            text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        raise ValueError("credential wiring request failed (response withheld)" if sensitive
                         else result.stderr.strip() or "Kubernetes request failed")
    return result.stdout


def get(kind, name, namespace):
    return json.loads(kube(["-n", namespace, "get", kind, name, "-o", "json"]))


def preflight(bundle):
    plan = json.loads((bundle / "PLAN.json").read_text())
    if plan["stage"] != "three-services-only" or plan["home_changes"] or plan["gateway_changes"]:
        raise ValueError("unexpected update scope")
    if {t["name"] for t in plan["targets"]} != {"lab-policy", "lab-runtime", "lab-portal-candidate"}:
        raise ValueError("unexpected service targets")
    for target in plan["targets"]:
        live = get("deployment", target["name"], target["namespace"])
        spec = live["spec"]["template"]["spec"]
        container = next(c for c in spec["containers"] if c["name"] == target["container"])
        if live["metadata"]["uid"] != target["uid"] or container["image"] not in (target["previous_image"], target["image"]):
            raise ValueError("service identity/image changed outside this update")
        if spec.get("nodeSelector", {}).get("kubernetes.io/hostname") != "lab-control-01":
            raise ValueError("service must use the node receiving the images")
        if spec not in (target["previous_pod_spec"], target["expected_pod_spec"]):
            raise ValueError("service configuration changed outside this update")
    for item in plan["preserved_claims"]:
        live = get("pvc", item["name"], item["namespace"])
        if live["metadata"]["uid"] != item["uid"] or live["spec"] != item["spec"]:
            raise ValueError("a preserved claim changed; review before updating")
    return plan


def wire_storage_role():
    # Only the selected role key is returned by kubectl; no credential is logged,
    # stored in the bundle, or passed through command-line arguments.
    value = kube(["-n", "lab-policy", "get", "secret", "lab-policy-tokens",
                  "-o", "jsonpath={.data.storage}"], sensitive=True).strip()
    if len(base64.b64decode(value, validate=True)) < 16:
        raise ValueError("storage role credential is missing or too short")
    existing = kube(["-n", "lab-runtime-system", "get", "secret", "lab-runtime-storage",
                     "--ignore-not-found", "-o", "name"])
    if existing.strip():
        current = kube(["-n", "lab-runtime-system", "get", "secret", "lab-runtime-storage",
                        "-o", "jsonpath={.data.token}"], sensitive=True).strip()
        if current != value:
            raise ValueError("existing storage Secret differs; it will not be overwritten")
        return
    kube(["create", "-f", "-"], body={"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
         "metadata": {"name": "lab-runtime-storage", "namespace": "lab-runtime-system",
                      "labels": {"app.kubernetes.io/part-of": "lab-coder"}},
         "data": {"token": value}}, sensitive=True)


def verify(bundle, plan):
    checks = {}
    for item in plan["preserved_claims"]:
        live = get("pvc", item["name"], item["namespace"])
        if live["metadata"]["uid"] != item["uid"] or live["spec"] != item["spec"]:
            raise ValueError("preserved claim identity differs after update")
    for item in plan["preserved_running_pods"]:
        live = get("pod", item["name"], item["namespace"])
        if live["metadata"]["uid"] != item["uid"] or not any(
                c["type"] == "Ready" and c["status"] == "True"
                for c in live["status"].get("conditions", [])):
            raise ValueError("an existing workspace is no longer ready")
    actor = "system:serviceaccount:lab-runtime-system:lab-runtime"
    for verb, resource, namespace in [("create", "pods", plan["pilot_namespaces"][0]),
                                      ("patch", "pods", plan["pilot_namespaces"][0]),
                                      ("delete", "pods", plan["pilot_namespaces"][0]),
                                      ("get", "volumes.longhorn.io", "longhorn-system")]:
        allowed = kube(["auth", "can-i", verb, resource, "--as=" + actor, "-n", namespace]).strip()
        if allowed != "yes":
            raise ValueError("required Runtime permission is not effective")
    checks["runtime_permissions"] = True
    provisioner = "system:serviceaccount:lab-coder-official:coder"
    for namespace in (plan["pilot_namespaces"][0], "longhorn-system"):
        denied = subprocess.run(["kubectl", "--request-timeout=12s", "auth", "can-i", "create",
                                 "backups.longhorn.io", "--as=" + provisioner, "-n", namespace],
                                env=ENV, text=True, capture_output=True, timeout=20)
        if denied.stdout.strip() != "no":
            raise ValueError("the provisioner unexpectedly has Longhorn backup write access")
    checks["provisioner_longhorn_write_denied"] = True
    portal = get("service", "lab-portal-candidate", "lab-portal-candidate")
    origin = "http://" + portal["spec"]["clusterIP"] + ":" + str(portal["spec"]["ports"][0]["port"])
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(origin + "/lab/", timeout=10) as response:
        html = response.read().decode()
    expected = (bundle / "contexts/lab-portal/html/index.html").read_text()
    if html != expected:
        raise ValueError("portal is not serving the newly built page")
    with opener.open(origin + "/lab/identity-config.json", timeout=10) as response:
        identity = json.load(response)
    if identity.get("schema_version") != "lab.identity-runtime.v1":
        raise ValueError("public login/logout runtime configuration is unavailable")
    checks.update(portal_new_html=True, identity_runtime_config=True, preserved_claims=True,
                  preserved_running_workspaces=True)
    (bundle / "checks/published.json").write_text(json.dumps(checks, indent=2) + "\n")
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        bundle = args.bundle.resolve(strict=True)
        plan = preflight(bundle)
        if not args.execute:
            print(json.dumps({"checked": True, "services": 3, "executed": False}))
            return 0
        imported = json.loads((bundle / "checks/imported.json").read_text())
        if not imported.get("imported") or set(imported["images"]) != {t["image"] for t in plan["targets"]}:
            raise ValueError("the three reviewed images must be imported first")
        wire_storage_role()
        kube(["apply", "-f", str(bundle / "deploy/runtime-roles.json")])
        for target in plan["targets"]:
            patch = json.loads((bundle / "deploy" / target["patch"]).read_text())
            kube(["-n", target["namespace"], "patch", "deployment", target["name"], "--type=merge",
                  "-p", json.dumps(patch)])
            print("waiting for " + target["name"], flush=True)
            kube(["--request-timeout=0", "-n", target["namespace"], "rollout", "status",
                  "deployment/" + target["name"], "--timeout=150s"], timeout=160)
        result = verify(bundle, plan)
        print(json.dumps({"updated": True, "services": 3, "checks": result}), flush=True)
        return 0
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print("Service update stopped: " + str(exc), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

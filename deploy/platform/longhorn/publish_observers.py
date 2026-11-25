#!/usr/bin/env python3
"""Update only the two reviewed observer images; default is read-only."""
import argparse
import copy
import json
import os
from pathlib import Path
import subprocess

ENV = os.environ.copy()
for key in ("NO_PROXY", "no_proxy"):
    ENV[key] = ENV.get(key, "") + ",lab-k8s-api"
TARGETS = {("lab-policy", "lab-policy"), ("lab-runtime-system", "lab-runtime")}


def kube(args, *, timeout=25):
    result = subprocess.run(["kubectl", "--request-timeout=12s", *args], env=ENV,
                            text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Kubernetes request failed")
    return result.stdout


def get(kind, name, namespace):
    return json.loads(kube(["-n", namespace, "get", kind, name, "-o", "json"]))


def checked_deployment(target):
    live = get("deployment", target["name"], target["namespace"])
    spec = live["spec"]["template"]["spec"]
    expected = copy.deepcopy(target["previous_pod_spec"])
    matches = [c for c in expected["containers"] if c["name"] == target["container"]]
    if len(matches) != 1:
        raise ValueError("unexpected container target")
    matches[0]["image"] = target["image"]
    if (live["metadata"]["uid"] != target["uid"] or live["spec"].get("replicas") != 1
            or spec not in (target["previous_pod_spec"], expected)
            or spec.get("nodeSelector", {}).get("kubernetes.io/hostname") != "lab-control-01"):
        raise ValueError("service identity/configuration changed outside this update")
    return live


def preserved(plan):
    for item in plan["preserved_claims"]:
        live = get("pvc", item["name"], item["namespace"])
        if live["metadata"]["uid"] != item["uid"] or live["spec"] != item["spec"]:
            raise ValueError("a preserved claim changed")
    for item in plan["preserved_running_pods"]:
        live = get("pod", item["name"], item["namespace"])
        if (live["metadata"]["uid"] != item["uid"] or not any(
                c["type"] == "Ready" and c["status"] == "True"
                for c in live["status"].get("conditions", []))):
            raise ValueError("the existing workspace is no longer ready")
    portal = get("deployment", "lab-portal-candidate", "lab-portal-candidate")
    if (portal["metadata"]["uid"] != plan["portal_uid"]
            or portal["spec"]["template"]["spec"] != plan["portal_pod_spec"]):
        raise ValueError("portal changed outside this backend-only update")


def preflight(bundle):
    plan = json.loads((bundle / "PLAN.json").read_text())
    rows = json.loads((bundle / "images.json").read_text())
    targets = plan["targets"]
    if (plan["stage"] != "observer-images-only" or plan["home_changes"]
            or plan["gateway_changes"] or plan["credential_changes"]
            or len(targets) != 2 or {(t["namespace"], t["name"]) for t in targets} != TARGETS
            or {r["name"] for r in rows} != {"lab-policy", "lab-runtime"} or len(rows) != 2):
        raise ValueError("unexpected update scope")
    for target in targets:
        row = next(r for r in rows if r["name"] == target["name"])
        if row["image"] != target["image"]:
            raise ValueError("deployment does not reference its prepared image")
        checked_deployment(target)
    preserved(plan)
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        bundle = args.bundle.resolve(strict=True)
        plan = preflight(bundle)
        if not args.execute:
            print(json.dumps({"checked": True, "services": 2, "executed": False}))
            return 0
        imported = json.loads((bundle / "checks/imported.json").read_text())
        if not imported.get("imported") or set(imported["images"]) != {t["image"] for t in plan["targets"]}:
            raise ValueError("import both prepared images first")
        for target in plan["targets"]:
            live = checked_deployment(target)
            containers = live["spec"]["template"]["spec"]["containers"]
            index = next(i for i, c in enumerate(containers) if c["name"] == target["container"])
            if containers[index]["image"] != target["image"]:
                patch = [{"op": "test", "path": "/metadata/resourceVersion", "value": live["metadata"]["resourceVersion"]},
                         {"op": "replace", "path": f"/spec/template/spec/containers/{index}/image", "value": target["image"]}]
                kube(["-n", target["namespace"], "patch", "deployment", target["name"],
                      "--type=json", "-p", json.dumps(patch)])
            print("waiting for " + target["name"], flush=True)
            kube(["--request-timeout=0", "-n", target["namespace"], "rollout", "status",
                  "deployment/" + target["name"], "--timeout=150s"], timeout=160)
        preserved(plan)
        result = {"updated": True, "services": 2, "portal_changed": False,
                  "home_changed": False, "lifecycle_checks": "pending_live_two_cycles"}
        (bundle / "checks/published.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result), flush=True)
        return 0
    except (ValueError, OSError, KeyError, StopIteration, subprocess.SubprocessError) as exc:
        print("Observer service update stopped: " + str(exc), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

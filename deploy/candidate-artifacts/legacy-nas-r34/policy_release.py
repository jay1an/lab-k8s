#!/usr/bin/env python3
"""Prepare/check/publish the R34K Policy/schema27 update; preserve user PVCs and Pods."""
import argparse
import copy
import json
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "deploy/coder-candidate/home-pilot-r22/operator"))
from common import ROOT, kubeops, private_write

TARGETS = {("lab-policy", "lab-policy", "lab-policy")}


def preserved(plan):
    claims = json.loads(kubeops.kube(["get", "pvc", "-A", "-o", "json"]))
    indexed = {(x["metadata"]["namespace"], x["metadata"]["name"]): x for x in claims["items"]}
    for old in plan["claims"]:
        obj = indexed[(old["namespace"], old["name"])]
        if obj["metadata"]["uid"] != old["uid"] or obj["spec"] != old["spec"]:
            raise ValueError("a preserved claim changed")
    for old in plan["running_workspace_pods"]:
        obj = kubeops.get("pod", old["name"], old["namespace"])
        if obj["metadata"]["uid"] != old["uid"] or obj["status"].get("phase") != "Running":
            raise ValueError("a running workspace changed; refresh the plan")


def checked(target):
    obj = kubeops.get("deployment", target["name"], target["namespace"])
    expected = copy.deepcopy(target["previous_pod_spec"])
    container = next(c for c in expected["containers"] if c["name"] == target["container"])
    container["image"] = target["image"]
    if (obj["metadata"]["uid"] != target["uid"] or obj["spec"].get("replicas") != 1
            or obj["spec"]["template"]["spec"] not in (target["previous_pod_spec"], expected)):
        raise ValueError("deployment configuration changed outside this image update")
    return obj


def patch(target, dry=False):
    obj = checked(target)
    index = next(i for i, c in enumerate(obj["spec"]["template"]["spec"]["containers"])
                 if c["name"] == target["container"])
    body = [{"op": "test", "path": "/metadata/resourceVersion", "value": obj["metadata"]["resourceVersion"]},
            {"op": "replace", "path": f"/spec/template/spec/containers/{index}/image", "value": target["image"]}]
    argv = ["-n", target["namespace"], "patch", "deployment", target["name"], "--type=json", "-p", json.dumps(body)]
    if dry:
        argv.append("--dry-run=server")
    kubeops.kube(argv)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=["prepare", "check", "publish"])
    p.add_argument("--bundle", type=Path, default=ROOT / "target/prepare-policy-r34k")
    args = p.parse_args()
    bundle = args.bundle.resolve(strict=True)
    rows = json.loads((bundle / "images.json").read_text())
    if len(rows) != 1 or {r["name"] for r in rows} != {"lab-policy"}:
        raise ValueError("unexpected image set")
    if args.phase == "prepare":
        if (bundle / "PLAN.json").exists():
            raise ValueError("plan already exists; use check")
        plan = {"stage": "r34k-policy-image", "source_ref": (bundle / "SOURCE_REF").read_text().strip(),
                "targets": [], "claims": [], "running_workspace_pods": [],
                "gateway_changed": False, "home_changed": False, "database_schema_migration_expected": True}
        for namespace, name, container in sorted(TARGETS):
            obj = kubeops.get("deployment", name, namespace)
            spec = obj["spec"]["template"]["spec"]
            if obj["spec"].get("replicas") != 1 or spec.get("nodeSelector", {}).get("kubernetes.io/hostname") != "lab-control-01":
                raise ValueError("expected one control-node service replica")
            row = next(r for r in rows if r["name"] == "lab-policy")
            plan["targets"].append({"namespace": namespace, "name": name, "container": container,
                "uid": obj["metadata"]["uid"], "image": row["image"], "previous_pod_spec": spec})
        claims = json.loads(kubeops.kube(["get", "pvc", "-A", "-o", "json"]))
        plan["claims"] = [{"namespace": c["metadata"]["namespace"], "name": c["metadata"]["name"],
                          "uid": c["metadata"]["uid"], "spec": c["spec"]} for c in claims["items"]]
        pods = json.loads(kubeops.kube(["get", "pods", "-A", "-o", "json"]))
        plan["running_workspace_pods"] = [{"namespace": x["metadata"]["namespace"], "name": x["metadata"]["name"],
            "uid": x["metadata"]["uid"]} for x in pods["items"]
            if x["metadata"]["namespace"].startswith("coder-u-") and x["status"].get("phase") == "Running"]
        for target in plan["targets"]:
            patch(target, dry=True)
        preserved(plan)
        private_write(bundle / "PLAN.json", plan)
        print(json.dumps({"prepared": True, "server_dry_run": True, "images": 1,
                          "claims": len(plan["claims"]), "running_workspaces": len(plan["running_workspace_pods"])}))
        return
    plan = json.loads((bundle / "PLAN.json").read_text())
    if (plan["stage"] != "r34k-policy-image" or len(plan["targets"]) != 1
            or {(t["namespace"], t["name"], t["container"]) for t in plan["targets"]} != TARGETS
            or {t["image"] for t in plan["targets"]} != {r["image"] for r in rows}):
        raise ValueError("unexpected deployment scope")
    preserved(plan)
    for target in plan["targets"]:
        checked(target)
    if args.phase == "check":
        print(json.dumps({"checked": True, "executed": False}))
        return
    imported = json.loads((bundle / "checks/imported.json").read_text())
    if (not imported.get("imported") or imported.get("count") != 1
            or imported.get("role") != "control"
            or set(imported["images"]) != {r["image"] for r in rows}):
        raise ValueError("import the control image in the operator terminal first")
    # This release adds the migration gate table; keep a verified, private pre-update dump.
    from common import trial_support
    trial_support.ops.backup_policy(bundle)
    for target in plan["targets"]:
        patch(target)
        kubeops.kube(["--request-timeout=0", "-n", target["namespace"], "rollout", "status",
                      "deployment/" + target["name"], "--timeout=150s"], timeout=160)
    preserved(plan)
    private_write(bundle / "checks/published.json", {"updated": True, "images": 1,
        "workspace_restarted": False, "home_changed": False, "database_schema_migration_expected": True,
        "network_changed": False, "gateway_changed": False})
    print(json.dumps({"updated": True, "images": 1, "workspace_restarted": False}))


if __name__ == "__main__":
    main()

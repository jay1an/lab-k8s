#!/usr/bin/env python3
"""Prepare/check/publish only the R31 Policy, Runtime and Portal image update."""
import argparse
import copy
import json
from pathlib import Path

from common import ROOT, kubeops, private_write

TARGETS = {("lab-policy", "lab-policy", "lab-policy"),
           ("lab-runtime-system", "lab-runtime", "lab-runtime"),
           ("lab-portal-candidate", "lab-portal-candidate", "portal")}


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
    p.add_argument("--bundle", type=Path, default=ROOT / "target/prepare-control-r31m")
    args = p.parse_args()
    bundle = args.bundle.resolve(strict=True)
    if args.phase == "publish" and (bundle / "HOLD.json").exists():
        raise ValueError("this candidate has an unresolved deployment hold; prepare the corrected bundle first")
    rows = json.loads((bundle / "images.json").read_text())
    if len(rows) != 3 or {r["name"] for r in rows} != {"lab-policy", "lab-runtime", "lab-portal"}:
        raise ValueError("unexpected image set")
    if args.phase == "prepare":
        if (bundle / "PLAN.json").exists():
            raise ValueError("plan already exists; use check")
        plan = {"stage": "r31-policy-runtime-portal-images", "source_ref": (bundle / "SOURCE_REF").read_text().strip(),
                "targets": [], "claims": [], "running_workspace_pods": [],
                "gateway_changed": False, "home_changed": False, "database_changed": False}
        for namespace, name, container in sorted(TARGETS):
            obj = kubeops.get("deployment", name, namespace)
            spec = obj["spec"]["template"]["spec"]
            if obj["spec"].get("replicas") != 1 or spec.get("nodeSelector", {}).get("kubernetes.io/hostname") != "lab-control-01":
                raise ValueError("expected one control-node service replica")
            row = next(r for r in rows if r["name"] == ("lab-portal" if container == "portal" else name))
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
        print(json.dumps({"prepared": True, "server_dry_run": True, "images": 3,
                          "claims": len(plan["claims"]), "running_workspaces": len(plan["running_workspace_pods"])}))
        return
    plan = json.loads((bundle / "PLAN.json").read_text())
    if (plan["stage"] != "r31-policy-runtime-portal-images" or len(plan["targets"]) != 3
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
    if (not imported.get("imported") or imported.get("count") != 3 or imported.get("role") != "control"
            or set(imported["images"]) != {r["image"] for r in rows}):
        raise ValueError("import the control images in the operator terminal first")
    # The new Runtime requires Home facts supplied by the new Policy.
    order = {"lab-policy": 0, "lab-runtime": 1, "lab-portal-candidate": 2}
    for target in sorted(plan["targets"], key=lambda t: order[t["name"]]):
        preserved(plan)
        patch(target)
        kubeops.kube(["--request-timeout=0", "-n", target["namespace"], "rollout", "status",
                      "deployment/" + target["name"], "--timeout=150s"], timeout=160)
    preserved(plan)
    private_write(bundle / "checks/published.json", {"updated": True, "images": 3,
        "workspace_restarted": False, "home_changed": False, "database_changed": False,
        "network_changed": False, "gateway_changed": False})
    print(json.dumps({"updated": True, "images": 3, "workspace_restarted": False}))


if __name__ == "__main__":
    main()

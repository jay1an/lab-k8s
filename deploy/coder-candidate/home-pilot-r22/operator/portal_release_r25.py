#!/usr/bin/env python3
"""Prepare/check/publish the two R25 images, preserving user Pods and claims."""
import argparse
import copy
import importlib.util
import os
import subprocess
from types import SimpleNamespace
import json
from pathlib import Path

from common import ROOT, kubeops, private_write

TARGETS = [("lab-policy", "lab-policy", "lab-policy"),
           ("lab-portal-candidate", "lab-portal-candidate", "portal")]


def rows_for(bundle):
    rows = json.loads((bundle / "images.json").read_text())
    if len(rows) != 2 or {r["name"] for r in rows} != {"lab-policy", "lab-portal"}:
        raise ValueError("only Policy and Portal images belong to this update")
    return rows


def preserved(plan):
    for item in plan["claims"]:
        obj = kubeops.get("pvc", item["name"], item["namespace"])
        if obj["metadata"]["uid"] != item["uid"] or obj["spec"] != item["spec"]:
            raise ValueError("a claim changed; retain data and refresh the plan")
    for item in plan["running_workspace_pods"]:
        obj = kubeops.get("pod", item["name"], item["namespace"])
        if obj["metadata"]["uid"] != item["uid"] or obj["status"].get("phase") != "Running":
            raise ValueError("a running workspace changed; refresh the plan")


def checked(target):
    obj = kubeops.get("deployment", target["name"], target["namespace"])
    expected = copy.deepcopy(target["previous_pod_spec"])
    containers = expected["containers"]
    index = next(i for i, c in enumerate(containers) if c["name"] == target["container"])
    containers[index]["image"] = target["image"]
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
    args = ["-n", target["namespace"], "patch", "deployment", target["name"],
            "--type=json", "-p", json.dumps(body)]
    if dry:
        args.append("--dry-run=server")
    kubeops.kube(args)


def prepare(bundle):
    if (bundle / "PLAN.json").exists():
        raise ValueError("plan already exists; use check instead of overwriting its baseline")
    rows = rows_for(bundle)
    plan = {"stage": "r25-policy-portal-images", "source_ref": rows[0]["source_ref"],
            "targets": [], "claims": [], "running_workspace_pods": [],
            "gateway_changes": False, "credential_changes": False, "home_changes": False}
    for ns, name, container in TARGETS:
        obj = kubeops.get("deployment", name, ns)
        image_name = "lab-policy" if name == "lab-policy" else "lab-portal"
        row = next(r for r in rows if r["name"] == image_name)
        if obj["spec"].get("replicas") != 1 or obj["spec"]["template"]["spec"].get("nodeSelector", {}).get("kubernetes.io/hostname") != "lab-control-01":
            raise ValueError("reviewed services must have one replica on the control node")
        plan["targets"].append({"namespace": ns, "name": name, "container": container,
                                "uid": obj["metadata"]["uid"], "image": row["image"],
                                "previous_pod_spec": obj["spec"]["template"]["spec"]})
    claims = json.loads(kubeops.kube(["get", "pvc", "-A", "-o", "json"]))
    for c in claims["items"]:
        plan["claims"].append({"namespace": c["metadata"]["namespace"], "name": c["metadata"]["name"],
                               "uid": c["metadata"]["uid"], "spec": c["spec"]})
    pods = json.loads(kubeops.kube(["get", "pods", "-A", "-o", "json"]))
    for pod in pods["items"]:
        if pod["metadata"]["namespace"].startswith("coder-u-") and pod["status"].get("phase") == "Running":
            plan["running_workspace_pods"].append({"namespace": pod["metadata"]["namespace"],
                "name": pod["metadata"]["name"], "uid": pod["metadata"]["uid"]})
    for t in plan["targets"]:
        patch(t, dry=True)
    preserved(plan)
    private_write(bundle / "PLAN.json", plan)
    print(json.dumps({"prepared": True, "server_dry_run": True, "images": 2,
                      "preserved_claims": len(plan["claims"]),
                      "preserved_running_pods": len(plan["running_workspace_pods"])}))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=["prepare", "check", "publish"])
    p.add_argument("--bundle", type=Path, default=ROOT / "target/prepare-portal-r25")
    args = p.parse_args()
    bundle = args.bundle.resolve(strict=True)
    if args.phase == "prepare":
        prepare(bundle)
        return
    plan = json.loads((bundle / "PLAN.json").read_text())
    rows = rows_for(bundle)
    if (plan["stage"] != "r25-policy-portal-images" or len(plan["targets"]) != 2
            or {(t["namespace"], t["name"], t["container"]) for t in plan["targets"]} != set(TARGETS)
            or {t["image"] for t in plan["targets"]} != {r["image"] for r in rows}):
        raise ValueError("unexpected update scope")
    preserved(plan)
    for target in plan["targets"]:
        checked(target)
    if args.phase == "check":
        print(json.dumps({"checked": True, "images": 2, "executed": False}))
        return
    imported = json.loads((bundle / "checks/imported.json").read_text())
    if not imported.get("imported") or set(imported["images"]) != {r["image"] for r in rows}:
        raise ValueError("import the two prepared images in the operator terminal first")
    # The new image applies additive migration 0025 during startup. Keep an
    # application-consistent dump before allowing that startup to change the DB.
    (bundle / "evidence").mkdir(mode=0o700, exist_ok=True)
    backup_spec = importlib.util.spec_from_file_location("r25_backup", ROOT / "deploy/coder-candidate/platform/r14/control_ops.py")
    backup = importlib.util.module_from_spec(backup_spec)
    backup_spec.loader.exec_module(backup)
    backup.ENV = dict(kubeops.ENV)
    def bounded_run(argv, **kwargs):
        result = subprocess.run([str(x) for x in argv], env=backup.ENV, capture_output=True, timeout=120, **kwargs)
        if result.returncode:
            raise RuntimeError("Policy backup command failed; credentials omitted")
        return result.stdout
    backup.run = bounded_run
    def bounded_subprocess(*args, **kwargs):
        kwargs.setdefault("timeout", 120)
        return subprocess.run(*args, **kwargs)
    backup.subprocess = SimpleNamespace(run=bounded_subprocess, PIPE=subprocess.PIPE)
    previous_umask = os.umask(0o077)
    try:
        backup.backup_policy(bundle)
    finally:
        os.umask(previous_umask)
    for target in plan["targets"]:
        patch(target)
        kubeops.kube(["--request-timeout=0", "-n", target["namespace"], "rollout", "status",
                      "deployment/" + target["name"], "--timeout=120s"], timeout=130)
    preserved(plan)
    private_write(bundle / "checks/published.json", {"updated": True, "images": 2,
                  "home_changed": False, "workspace_restarted": False, "gateway_changed": False})
    print(json.dumps({"updated": True, "images": 2, "workspace_restarted": False}))


if __name__ == "__main__":
    main()

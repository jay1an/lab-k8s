#!/usr/bin/env python3
"""Publish only the prepared Runtime image and its reviewed public gateway input."""
import argparse
import copy
import json

from common import ROOT, kubeops

PACKAGE = ROOT / "target/prepare-runtime-r22k"
GATEWAY = "192.168.1.205"


def expected(plan):
    target = plan["targets"][0]
    spec = copy.deepcopy(target["previous_pod_spec"])
    c = next(c for c in spec["containers"] if c["name"] == "lab-runtime")
    if any(a.startswith("--workspace-public-gateway") for a in c.get("args", [])):
        raise ValueError("unexpected previous gateway argument")
    if any(e["name"] == "LAB_WORKSPACE_PUBLIC_GATEWAY" for e in c.get("env", [])):
        raise ValueError("unexpected previous gateway environment")
    c["image"] = target["image"]
    c["args"] = c["args"] + ["--workspace-public-gateway=" + GATEWAY]
    c["env"] = c["env"] + [{"name": "LAB_WORKSPACE_PUBLIC_GATEWAY", "value": GATEWAY}]
    return spec


def preflight():
    plan = json.loads((PACKAGE / "PLAN.json").read_text())
    rows = json.loads((PACKAGE / "images.json").read_text())
    if (plan["stage"] != "runtime-public-gateway-update" or plan["public_gateway"] != GATEWAY
            or plan["host_gateway_changes"] or len(plan["targets"]) != 1 or len(rows) != 1):
        raise ValueError("unexpected update scope")
    target = plan["targets"][0]
    if ((target["namespace"], target["name"], target["container"]) !=
            ("lab-runtime-system", "lab-runtime", "lab-runtime")
            or rows[0]["name"] != "lab-runtime" or rows[0]["image"] != target["image"]):
        raise ValueError("only the reviewed Runtime image may be published")
    after = expected(plan)
    live = kubeops.get("deployment", "lab-runtime", "lab-runtime-system")
    if (live["metadata"]["uid"] != target["uid"] or live["spec"].get("replicas") != 1
            or live["spec"]["template"]["spec"] not in (target["previous_pod_spec"], after)
            or after.get("nodeSelector", {}).get("kubernetes.io/hostname") != "lab-control-01"):
        raise ValueError("Runtime identity or unrelated configuration changed")
    kubeops.preserved(plan)
    return plan, live, after


def patch_for(live, after):
    index = next(i for i, c in enumerate(live["spec"]["template"]["spec"]["containers"]) if c["name"] == "lab-runtime")
    c = after["containers"][index]
    return [{"op": "test", "path": "/metadata/uid", "value": live["metadata"]["uid"]},
            {"op": "test", "path": "/metadata/resourceVersion", "value": live["metadata"]["resourceVersion"]},
            *[{"op": "replace", "path": f"/spec/template/spec/containers/{index}/{key}", "value": c[key]}
              for key in ("image", "args", "env")]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.execute and args.dry_run:
        raise ValueError("choose dry-run or execution")
    plan, live, after = preflight()
    patch = patch_for(live, after)
    if args.dry_run:
        kubeops.kube(["-n", "lab-runtime-system", "patch", "deployment", "lab-runtime", "--type=json",
                      "-p", json.dumps(patch), "--dry-run=server", "-o", "name"])
    if not args.execute:
        print(json.dumps({"checked": True, "services": 1, "gateway": GATEWAY, "server_dry_run": args.dry_run}))
        return
    imported = json.loads((PACKAGE / "checks/imported.json").read_text())
    if not imported.get("imported") or imported["images"] != [plan["targets"][0]["image"]]:
        raise ValueError("import the single prepared Runtime image first")
    if live["spec"]["template"]["spec"] != after:
        kubeops.kube(["-n", "lab-runtime-system", "patch", "deployment", "lab-runtime", "--type=json", "-p", json.dumps(patch)])
    print("waiting for Runtime", flush=True)
    kubeops.kube(["--request-timeout=0", "-n", "lab-runtime-system", "rollout", "status",
                  "deployment/lab-runtime", "--timeout=150s"], timeout=160)
    preflight()
    result = {"updated": True, "services": 1, "gateway": GATEWAY, "host_gateway_changed": False,
              "claims_preserved": len(plan["preserved_claims"]), "agent_connection": "not yet verified"}
    (PACKAGE / "checks/published.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()

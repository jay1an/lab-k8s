#!/usr/bin/env python3
"""Publish only the accepted Chinese/no-Scratch template; leave running builds alone."""
import json
import os
from pathlib import Path
import subprocess
import sys

from common import ROOT, private_write, kubeops, trial_support
from gateway_template import owner_client
from portal_disk_release import preserved
import portal_disk_template as template

BUNDLE = ROOT / "target/prepare-template-r24"
OLD = "2a17498c-04fe-49b9-8f38-2e0090779614"


def capture():
    plan = {"stage": "r24-template-only", "claims": [], "running_workspace_pods": []}
    for obj in json.loads(kubeops.kube(["get", "pvc", "-A", "-o", "json"]))["items"]:
        plan["claims"].append({"name": obj["metadata"]["name"], "namespace": obj["metadata"]["namespace"],
                               "uid": obj["metadata"]["uid"], "spec": obj["spec"]})
    for obj in json.loads(kubeops.kube(["get", "pods", "-A", "-o", "json"]))["items"]:
        if obj["metadata"]["namespace"].startswith("coder-u-") and obj["status"].get("phase") == "Running":
            plan["running_workspace_pods"].append({"name": obj["metadata"]["name"],
                "namespace": obj["metadata"]["namespace"], "uid": obj["metadata"]["uid"]})
    private_write(BUNDLE / "PLAN.json", plan)
    return plan


def main():
    os.umask(0o077)
    BUNDLE.mkdir(mode=0o700, exist_ok=True)
    plan = json.loads((BUNDLE / "PLAN.json").read_text()) if (BUNDLE / "PLAN.json").exists() else capture()
    preserved(plan)
    if not (BUNDLE / "template/prepared.json").exists():
        (BUNDLE / "SOURCE_REF").write_text(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True))
        template.BUNDLE, template.OLD, template.VERSION_NAME_PREFIX = BUNDLE, OLD, "r24-zh-"
        sys.argv = [sys.argv[0], "prepare"]
        template.main()
    prepared = json.loads((BUNDLE / "template/prepared.json").read_text())
    with trial_support.maintenance(BUNDLE) as token:
        api = owner_client(token)
        before, _ = api.call("GET", "/api/v2/templates/" + template.TEMPLATE)
        if before["active_version_id"] not in (OLD, prepared["new_version_id"]):
            raise ValueError("active version changed outside this source-only update")
        parameters, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"] + "/rich-parameters")
        old_parameters, _ = api.call("GET", "/api/v2/templateversions/" + OLD + "/rich-parameters")
        names = {p["name"] for p in parameters}
        if names != {p["name"] for p in old_parameters} - {"scratch_gib"}:
            raise ValueError("more than the obsolete Scratch parameter changed")
        expected = {"cpu": "CPU（vCPU）", "memory": "内存（GiB）", "environment": "环境版本",
                    "host": "计算节点", "gpu_count": "GPU 数量"}
        if any(p["display_name"] != expected[p["name"]] for p in parameters):
            raise ValueError("the imported parameter labels do not match the accepted Chinese source")
        old, _ = api.call("GET", "/api/v2/templateversions/" + OLD + "/variables")
        new, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"] + "/variables")
        if not template.same_variables(old, new):
            raise ValueError("template variables changed outside the reviewed source update")
        private_write(BUNDLE / "template/parameters.json", parameters)
        if before["active_version_id"] != prepared["new_version_id"]:
            api.call("PATCH", "/api/v2/templates/" + template.TEMPLATE + "/versions", {"id": prepared["new_version_id"]})
        after, _ = api.call("GET", "/api/v2/templates/" + template.TEMPLATE)
        if after["active_version_id"] != prepared["new_version_id"]:
            raise ValueError("template activation did not match")
    preserved(plan)
    prepared.update(active_switched=True, scratch_visible=False, workspace_restarted=False,
                    runtime_image_updated=False)
    private_write(BUNDLE / "template/activated.json", prepared)
    print(json.dumps({"template_active": prepared["new_version_id"], "scratch_visible": False,
                      "parameters": [{"name": p["name"], "display_name": p["display_name"]} for p in parameters],
                      "workspace_restarted": False, "runtime_image_updated": False}))


if __name__ == "__main__":
    main()

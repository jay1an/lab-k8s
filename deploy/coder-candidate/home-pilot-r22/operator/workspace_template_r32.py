#!/usr/bin/env python3
"""Prepare/activate the accepted terminal-monitor template, preserving user workloads."""
import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import time
import urllib.request
import uuid

from common import BASE, ROOT, kubeops, private_write, trial_support
from gateway_template import owner_client

SOURCE = "c9ec61c0f66514e2df8332e43285c04285b06d14"
TEMPLATE = "68050cc3-94a0-4f31-95ba-8cefacb957fd"
OLD = "69d92772-2fa8-496f-a95a-18ea5884b67e"
DEFAULT_BUNDLE = ROOT / "target/prepare-template-r32"


def snapshot():
    def items(kind):
        return json.loads(kubeops.kube(["get", kind, "-A", "-o", "json"]))["items"]
    claims = {row["metadata"]["namespace"] + "/" + row["metadata"]["name"]:
              {"uid": row["metadata"]["uid"], "spec": row["spec"]} for row in items("pvc")}
    quotas = {row["metadata"]["namespace"] + "/" + row["metadata"]["name"]:
              row["spec"] for row in items("resourcequota")}
    pods = {}
    for row in items("pods"):
        if not row["metadata"].get("labels", {}).get("lab.example/workspace-id"):
            continue
        if row["status"].get("phase") not in ("Running", "Pending"):
            continue
        pods[row["metadata"]["namespace"] + "/" + row["metadata"]["name"]] = {
            "uid": row["metadata"]["uid"], "node": row["spec"].get("nodeName"),
            "containers": [{"name": c["name"], "image": c["image"], "resources": c.get("resources", {})}
                           for c in row["spec"]["containers"]]}
    return {"claims": claims, "quotas": quotas, "workspace_pods": pods}


def preserved(bundle):
    baseline = json.loads((bundle / "before.json").read_text())
    if snapshot() != baseline:
        raise ValueError("workload/storage/quota baseline changed; inspect before proceeding")


def product_ready():
    subprocess.run(["git", "diff", "--quiet", SOURCE, "--", "deploy/coder-pilot/workspace",
                    "deploy/workspace-observability-r31"], cwd=ROOT, check=True)
    for name, count in (("review-r32g-integrated", 10), ("review-r32h-agent-environment", 4)):
        result = json.loads((ROOT / "target" / name / "review.json").read_text())
        if result.get("failed") != 0 or result.get("passed") != count:
            raise ValueError("accepted focused review evidence is absent")


def variables(rows):
    return {row["name"]: row["value"] for row in rows}


def verify(api, row):
    version, _ = api.call("GET", "/api/v2/templateversions/" + row["new_version_id"])
    old, _ = api.call("GET", "/api/v2/templateversions/" + OLD + "/variables")
    new, _ = api.call("GET", "/api/v2/templateversions/" + row["new_version_id"] + "/variables")
    parameters, _ = api.call("GET", "/api/v2/templateversions/" + row["new_version_id"] + "/rich-parameters")
    if version.get("template_id") != TEMPLATE or version["job"]["status"] != "succeeded":
        raise ValueError("the new template import has not succeeded")
    if variables(new) != variables(old):
        raise ValueError("template variables changed; only source files may change in this release")
    if {parameter["name"] for parameter in parameters} != {"cpu", "memory", "environment", "host", "gpu_count"}:
        raise ValueError("unexpected workspace parameter set")


def prepare_archive(bundle):
    archive = subprocess.run(["git", "archive", "--format=tar", SOURCE + ":deploy/coder-pilot/workspace"],
                             cwd=ROOT, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        members = {item.name: item for item in tar.getmembers() if item.isfile()}
        for name in ("main.tf", "scripts/workspace-monitor.py", "scripts/workspace-status.py", "scripts/ensure_cli_path.py"):
            if name not in members:
                raise ValueError("required template source is absent: " + name)
        if any(name.startswith("/") or ".." in Path(name).parts or ".terraform/" in name for name in members):
            raise ValueError("invalid archive layout")
    path = bundle / "template/workspace-template.tar"
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as output:
        output.write(archive)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("inspect", "prepare", "check", "activate"), default="inspect", nargs="?")
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    args = parser.parse_args()
    os.umask(0o077)
    product_ready()
    bundle = args.bundle.resolve()
    if args.phase == "inspect":
        before = snapshot()
        print(json.dumps({"ready": True, "source_ref": SOURCE, "PVC_count": len(before["claims"]),
                          "running_or_pending_workspaces": len(before["workspace_pods"]), "changes_applied": False}))
        return
    for name in ("private", "evidence", "template"):
        (bundle / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    plan = bundle / "PLAN.json"
    if not plan.exists():
        if args.phase != "prepare":
            raise ValueError("prepare the bundle before publication")
        private_write(bundle / "before.json", snapshot())
        private_write(plan, {"source_ref": SOURCE, "template_id": TEMPLATE, "old_version_id": OLD,
                             "only_change": "terminal monitor and shell discovery", "restart_existing_workspaces": False})
    expected = json.loads(plan.read_text())
    if (expected.get("source_ref"), expected.get("template_id"), expected.get("old_version_id")) != (SOURCE, TEMPLATE, OLD):
        raise ValueError("bundle belongs to another release")
    preserved(bundle)
    marker = bundle / "template/created.json"
    row = json.loads(marker.read_text()) if marker.exists() else None
    with trial_support.maintenance(bundle) as token:
        api = owner_client(token)
        current, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
        if current["active_version_id"] not in (OLD, row["new_version_id"] if row else OLD):
            raise ValueError("the active template changed outside this release")
        if row is None:
            if args.phase != "prepare":
                raise ValueError("prepare an inactive template first")
            archive = prepare_archive(bundle)
            old_version, _ = api.call("GET", "/api/v2/templateversions/" + OLD)
            old_values, _ = api.call("GET", "/api/v2/templateversions/" + OLD + "/variables")
            private_write(bundle / "private/template-values.json", old_values)
            request = urllib.request.Request(BASE + "/api/v2/files", method="POST", data=archive.read_bytes(),
                                             headers={**api.headers, "Content-Type": "application/x-tar"})
            with api.opener.open(request, timeout=30) as response:
                file_id = str(uuid.UUID(json.load(response)["hash"]))
            version, _ = api.call("POST", "/api/v2/organizations/" + old_version["job"]["organization_id"] + "/templateversions",
                                  {"template_id": TEMPLATE, "name": "r32-monitor-" + uuid.uuid4().hex[:8],
                                   "storage_method": "file", "file_id": file_id, "provisioner": "terraform",
                                   "user_variable_values": [{"name": key, "value": value} for key, value in variables(old_values).items()]}, expected=(201,))
            row = {"template_id": TEMPLATE, "old_version_id": OLD, "new_version_id": version["id"],
                   "source_ref": SOURCE, "active_switched": False}
            private_write(marker, row)
        if args.phase == "prepare":
            deadline = time.monotonic() + 180
            previous = None
            while time.monotonic() < deadline:
                version, _ = api.call("GET", "/api/v2/templateversions/" + row["new_version_id"])
                state = version["job"]["status"]
                if state != previous:
                    print("inactive template import: " + state, flush=True)
                    previous = state
                if state in ("succeeded", "failed", "canceled"):
                    break
                time.sleep(2)
            if state != "succeeded":
                private_write(bundle / "template/import-failed.json", version["job"])
                raise ValueError("template import did not succeed; active version retained")
        verify(api, row)
        preserved(bundle)
        if args.phase == "activate":
            api.call("PATCH", "/api/v2/templates/" + TEMPLATE + "/versions", {"id": row["new_version_id"]})
            after, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
            if after["active_version_id"] != row["new_version_id"]:
                raise ValueError("template activation failed verification")
            row["active_switched"] = True
            private_write(bundle / "template/activated.json", row)
        else:
            after, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
            if after["active_version_id"] != current["active_version_id"]:
                raise ValueError("inactive preparation changed the active template")
            row["import_succeeded"] = True
            private_write(bundle / "template/prepared.json", row)
    preserved(bundle)
    print(json.dumps({"template_version_id": row["new_version_id"], "active_switched": row["active_switched"],
                      "existing_workspaces_restarted": False}), flush=True)


if __name__ == "__main__":
    main()

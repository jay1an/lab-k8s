#!/usr/bin/env python3
"""Prepare/check/activate the accepted R31 template without rebuilding workspaces."""
import argparse
import json
import os
from pathlib import Path
import time
import urllib.request
import uuid

from common import ROOT, BASE, private_write, trial_support, kubeops
from gateway_template import owner_client
from control_release_r31 import preserved, approved_claims

TEMPLATE = "68050cc3-94a0-4f31-95ba-8cefacb957fd"
OLD = "c2e8547b-71c1-48c0-89fc-41b7bee656e9"


def expected_variables(old, claims):
    values = {v["name"]: v["value"] for v in old}
    values["public_volume_claims"] = json.dumps(claims, sort_keys=True, separators=(",", ":"))
    return values


def check(api, prepared, old, claims):
    version, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"])
    variables, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"] + "/variables")
    params, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"] + "/rich-parameters")
    if version["job"]["status"] != "succeeded" or version.get("template_id") != TEMPLATE:
        raise ValueError("inactive R31 template import is not successful")
    if {v["name"]: v["value"] for v in variables} != expected_variables(old, claims):
        raise ValueError("template variables changed outside the two-owner public approval")
    if {p["name"] for p in params} != {"cpu", "memory", "environment", "host", "gpu_count"}:
        raise ValueError("unexpected workspace parameters")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["prepare", "check", "activate"])
    parser.add_argument("--bundle", type=Path, default=ROOT / "target/prepare-control-r31q")
    args = parser.parse_args()
    os.umask(0o077)
    bundle = args.bundle.resolve(strict=True)
    (bundle / "private").mkdir(mode=0o700, exist_ok=True)
    plan = json.loads((bundle / "PLAN.json").read_text())
    preserved(plan)
    if not json.loads((bundle / "checks/published.json").read_text()).get("updated"):
        raise ValueError("publish R31 control services before changing the template")
    claims = approved_claims(bundle)
    for owner, names in claims.items():
        for name in names:
            pvc = kubeops.get("pvc", name, "coder-u-" + owner)
            if pvc["status"]["phase"] != "Bound" or pvc["spec"]["accessModes"] != ["ReadOnlyMany"]:
                raise ValueError("public claim is not bound read-only")
    marker = bundle / "template/created.json"
    prepared = json.loads(marker.read_text()) if marker.exists() else None
    with trial_support.maintenance(bundle) as token:
        api = owner_client(token)
        current, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
        if current["active_version_id"] not in (OLD, prepared["new_version_id"] if prepared else OLD):
            raise ValueError("active template changed outside the reviewed update")
        old_version, _ = api.call("GET", "/api/v2/templateversions/" + OLD)
        old, _ = api.call("GET", "/api/v2/templateversions/" + OLD + "/variables")
        if prepared is None:
            if args.phase != "prepare":
                raise ValueError("prepare an inactive template first")
            values = expected_variables(old, claims)
            private_write(bundle / "private/template-values.json", values)
            req = urllib.request.Request(BASE + "/api/v2/files", method="POST",
                data=(bundle / "template/workspace-template.tar").read_bytes(),
                headers={**api.headers, "Content-Type": "application/x-tar"})
            with api.opener.open(req, timeout=30) as response:
                file_id = str(uuid.UUID(json.load(response)["hash"]))
            version, _ = api.call("POST", "/api/v2/organizations/" + old_version["job"]["organization_id"] + "/templateversions",
                {"template_id": TEMPLATE, "name": "r31-runtime-nas-" + uuid.uuid4().hex[:8],
                 "storage_method": "file", "file_id": file_id, "provisioner": "terraform",
                 "user_variable_values": [{"name": k, "value": v} for k, v in values.items()]}, expected=(201,))
            prepared = {"template_id": TEMPLATE, "old_version_id": OLD, "new_version_id": version["id"],
                "source_ref": (bundle / "SOURCE_REF").read_text().strip(), "active_switched": False}
            private_write(marker, prepared)
        if args.phase == "prepare":
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                version, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"])
                if version["job"]["status"] in ("succeeded", "failed", "canceled"):
                    break
                time.sleep(1)
            if version["job"]["status"] != "succeeded":
                private_write(bundle / "template/import-failed.json", version["job"])
                raise ValueError("inactive R31 import failed; preserve evidence")
        check(api, prepared, old, claims)
        if args.phase == "activate":
            preserved(plan)
            api.call("PATCH", "/api/v2/templates/" + TEMPLATE + "/versions", {"id": prepared["new_version_id"]})
            after, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
            if after["active_version_id"] != prepared["new_version_id"]:
                raise ValueError("template activation did not match")
            prepared["active_switched"] = True
            private_write(bundle / "template/activated.json", prepared)
        else:
            after, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
            if after["active_version_id"] != current["active_version_id"]:
                raise ValueError("inactive template preparation changed the active version")
            prepared["import_succeeded"] = True
            private_write(bundle / "template/prepared.json", prepared)
    preserved(plan)
    print(json.dumps({"template_version_id": prepared["new_version_id"],
        "active_switched": prepared["active_switched"], "workspace_restarted": False}), flush=True)


if __name__ == "__main__":
    main()

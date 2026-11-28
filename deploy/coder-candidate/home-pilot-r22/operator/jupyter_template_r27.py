#!/usr/bin/env python3
"""Publish the environment-aware Jupyter template without rebuilding any workspace."""
import argparse
import json
import os
import time
import urllib.request
import uuid

from common import ROOT, BASE, private_write, trial_support, kubeops
from gateway_template import owner_client
from development_release_r26 import preserved

BUNDLE = ROOT / "target/prepare-portal-r27"
TEMPLATE = "68050cc3-94a0-4f31-95ba-8cefacb957fd"
OLD = "793165ff-3608-4b4d-84b0-d56644bdb93b"
# The preliminary worker suggestion contained a dot and fails the template's
# DNS-label validation. This is a new, unpublished ID; no old ID is remapped.
ENVIRONMENT = "cpu-dev-diagnostics-r26"
IMAGE = "lab.local/cpu-dev-diag@sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737"


def expected_variables(old):
    values = {v["name"]: v["value"] for v in old}
    catalog = json.loads(values["image_catalog"])
    if catalog.get(ENVIRONMENT) != IMAGE:
        raise ValueError("approved diagnostics image mapping changed")
    values["environment_jupyterlab"] = json.dumps({key: key == ENVIRONMENT for key in catalog})
    return values


def verify(api, prepared, old):
    version, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"])
    variables, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"] + "/variables")
    params, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"] + "/rich-parameters")
    if version["job"]["status"] != "succeeded" or version.get("template_id") != TEMPLATE:
        raise ValueError("the inactive template import is not successful")
    if {v["name"]: v["value"] for v in variables} != expected_variables(old):
        raise ValueError("template inputs changed outside the reviewed environment capability input")
    if {p["name"] for p in params} != {"cpu", "memory", "environment", "host", "gpu_count"}:
        raise ValueError("unexpected workspace parameters")
    environment = next(p for p in params if p["name"] == "environment")
    if environment["default_value"] != ENVIRONMENT or {o["value"] for o in environment["options"]} != set(json.loads(expected_variables(old)["image_catalog"])):
        raise ValueError("environment choices/default differ from the reviewed catalog")
    private_write(BUNDLE / "template/parameters.json", params)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=["prepare", "check", "activate"])
    args = p.parse_args()
    os.umask(0o077)
    plan = json.loads((BUNDLE / "PLAN.json").read_text())
    preserved(plan)
    if not json.loads((ROOT / "target/prepare-development-r26/checks/published.json").read_text()).get("updated"):
        raise ValueError("publish the accepted control services first")
    for node in ["lab-t4-01", "lab-t4-02"]:
        obj = kubeops.get("node", node, "default")
        if not any(IMAGE in im.get("names", []) for im in obj["status"].get("images", [])):
            raise ValueError("new image is absent from node inventory: " + node)
    if not all(json.loads((BUNDLE / "checks/image-paths.json").read_text()).values()):
        raise ValueError("flock/editor/Jupyter executable paths are not verified")
    marker = BUNDLE / "template/created.json"
    with trial_support.maintenance(BUNDLE) as token:
        api = owner_client(token)
        before, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
        old_version, _ = api.call("GET", "/api/v2/templateversions/" + OLD)
        old, _ = api.call("GET", "/api/v2/templateversions/" + OLD + "/variables")
        prepared = json.loads(marker.read_text()) if marker.exists() else None
        if before["active_version_id"] not in (OLD, prepared["new_version_id"] if prepared else OLD):
            raise ValueError("active version changed outside this update")
        if prepared is None:
            if args.phase != "prepare":
                raise ValueError("prepare an inactive version first")
            values = expected_variables(old)
            private_write(BUNDLE / "private/r27-template-values.json", values)
            req = urllib.request.Request(BASE + "/api/v2/files", method="POST",
                data=(BUNDLE / "template/workspace-template.tar").read_bytes(),
                headers={**api.headers, "Content-Type": "application/x-tar"})
            with api.opener.open(req, timeout=30) as response:
                file_id = str(uuid.UUID(json.load(response)["hash"]))
            version, _ = api.call("POST", "/api/v2/organizations/" + old_version["job"]["organization_id"] + "/templateversions",
                {"template_id": TEMPLATE, "name": "r27-jupyter-" + uuid.uuid4().hex[:8],
                 "storage_method": "file", "file_id": file_id, "provisioner": "terraform",
                 "user_variable_values": [{"name": k, "value": v} for k, v in values.items()]}, expected=(201,))
            prepared = {"template_id": TEMPLATE, "old_version_id": OLD, "new_version_id": version["id"],
                        "environment": ENVIRONMENT, "image": IMAGE, "active_switched": False}
            private_write(marker, prepared)
        if args.phase == "prepare":
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                version, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"])
                if version["job"]["status"] in ("succeeded", "failed", "canceled"):
                    break
                time.sleep(1)
            if version["job"]["status"] != "succeeded":
                private_write(BUNDLE / "template/import-failed.json", version["job"])
                raise ValueError("inactive import failed; preserve evidence")
        verify(api, prepared, old)
        if args.phase == "activate":
            preserved(plan)
            api.call("PATCH", "/api/v2/templates/" + TEMPLATE + "/versions", {"id": prepared["new_version_id"]})
            after, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
            if after["active_version_id"] != prepared["new_version_id"]:
                raise ValueError("activation did not match the prepared version")
            prepared["active_switched"] = True
            private_write(BUNDLE / "template/activated.json", prepared)
        else:
            private_write(BUNDLE / "template/prepared.json", prepared)
    preserved(plan)
    print(json.dumps({**prepared, "workspace_restarted": False, "jupyter_app_enabled": True}))


if __name__ == "__main__":
    main()

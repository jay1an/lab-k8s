#!/usr/bin/env python3
"""Prepare an inactive R23 version; activate only after the reviewed service update."""
import argparse
import json
import os
import shutil
import subprocess
import tarfile
import time
import urllib.error
import urllib.request
import uuid

from common import ROOT, BASE, private_write, trial_support
from gateway_template import owner_client
from portal_disk_release import preserved

BUNDLE = ROOT / "target/prepare-portal-r23"
TEMPLATE = "68050cc3-94a0-4f31-95ba-8cefacb957fd"
OLD = "e4438569-8a58-40f8-a4c7-f04670f7946d"
VERSION_NAME_PREFIX = "r23-disk-"


def same_variables(old, new):
    before = {v["name"]: v["value"] for v in old}
    after = {v["name"]: v["value"] for v in new}
    # The current module adds two optional switches absent from the older
    # uploaded source. Both must remain disabled; all existing values are exact.
    additions = set(after) - set(before)
    return (set(before) <= set(after) and all(after[k] == v for k, v in before.items())
            and additions <= {"enable_ssd", "jupyter_subdomain"}
            and all(after[k] == "false" for k in additions))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", nargs="?", choices=["prepare", "verify", "activate"], default="prepare")
    phase = parser.parse_args().phase
    for name in ("private", "evidence", "template"):
        (BUNDLE / name).mkdir(mode=0o700, exist_ok=True)
    marker = BUNDLE / "template/prepared.json"
    if phase == "verify":
        prepared = json.loads((BUNDLE / "template/created.json").read_text())
        with trial_support.maintenance(BUNDLE) as token:
            api = owner_client(token)
            before, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
            version, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"])
            old, _ = api.call("GET", "/api/v2/templateversions/" + OLD + "/variables")
            new, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"] + "/variables")
            if (before["active_version_id"] != OLD or version.get("template_id") != TEMPLATE
                    or version["job"]["status"] != "succeeded" or not same_variables(old, new)):
                raise ValueError("inactive template verification failed")
        prepared["import_succeeded"] = True
        private_write(marker, prepared)
        print(json.dumps({"inactive_template_ready": True, "new_version_id": prepared["new_version_id"], "active_switched": False}))
        return
    if phase == "activate":
        published = json.loads((BUNDLE / "checks/published.json").read_text())
        prepared = json.loads(marker.read_text())
        if not published.get("updated") or not prepared.get("import_succeeded") or prepared["template_id"] != TEMPLATE:
            raise ValueError("publish the reviewed service images before template activation")
        plan = json.loads((BUNDLE / "PLAN.json").read_text())
        preserved(plan)
        with trial_support.maintenance(BUNDLE) as token:
            api = owner_client(token)
            before, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
            if before["active_version_id"] not in (OLD, prepared["new_version_id"]):
                raise ValueError("active version changed outside the prepared update")
            version, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"])
            if version["job"]["status"] != "succeeded" or version.get("template_id") != TEMPLATE:
                raise ValueError("the prepared template import is not successful")
            old, _ = api.call("GET", "/api/v2/templateversions/" + OLD + "/variables")
            new, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"] + "/variables")
            if not same_variables(old, new):
                raise ValueError("template inputs changed outside the prepared update")
            api.call("PATCH", "/api/v2/templates/" + TEMPLATE + "/versions", {"id": prepared["new_version_id"]})
            after, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
            if after["active_version_id"] != prepared["new_version_id"]:
                raise ValueError("template activation did not match the prepared version")
        preserved(plan)
        prepared["active_switched"] = True
        private_write(BUNDLE / "template/activated.json", prepared)
        print(json.dumps({"template_activated": True, "workspace_restarted": False}))
        return
    if marker.exists():
        raise ValueError("an inactive template is already prepared; retain it")
    created = BUNDLE / "template/created.json"
    if created.exists():
        failed = BUNDLE / "template/import-failed.json"
        if not failed.exists() or json.loads(failed.read_text()).get("status") not in ("failed", "canceled"):
            raise ValueError("an earlier import may still be running; inspect it before retrying")
        previous = json.loads(created.read_text())
        history = BUNDLE / "template" / previous["new_version_id"]
        history.mkdir(mode=0o700, exist_ok=True)
        for path in (created, failed, BUNDLE / "template/workspace-template.tar"):
            shutil.move(str(path), str(history / path.name))
    source = ROOT / "deploy/coder-pilot/workspace"
    files = subprocess.check_output(["git", "ls-files", "--", str(source)], cwd=ROOT, text=True).splitlines()
    archive = BUNDLE / "template/workspace-template.tar"
    with tarfile.open(archive, "w") as tar:
        # Coder's extractor requires directory headers before nested files.
        relative = [(ROOT / name).relative_to(source) for name in files]
        directories = {parent for path in relative for parent in path.parents}
        for path in sorted(directories, key=lambda p: (len(p.parts), str(p))):
            tar.add(source / path, arcname=str(path), recursive=False)
        for name in files:
            path = ROOT / name
            tar.add(path, arcname=str(path.relative_to(source)), recursive=False)
    with tarfile.open(archive) as tar:
        if "scripts/personal_disk_usage.sh" not in tar.getnames():
            raise ValueError("new metadata script is missing from the actual source archive")
    with trial_support.maintenance(BUNDLE) as token:
        api = owner_client(token)
        before, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
        if before["active_version_id"] != OLD:
            raise ValueError("active template changed; review before creating a new version")
        old, _ = api.call("GET", "/api/v2/templateversions/" + OLD)
        variables, _ = api.call("GET", "/api/v2/templateversions/" + OLD + "/variables")
        values = [{"name": v["name"], "value": v["value"]} for v in variables]
        private_write(BUNDLE / "private/template-variables.json", values)
        req = urllib.request.Request(BASE + "/api/v2/files", method="POST", data=archive.read_bytes(),
            headers={**api.headers, "Content-Type": "application/x-tar"})
        try:
            with api.opener.open(req, timeout=30) as response:
                uploaded = json.load(response)
        except urllib.error.HTTPError as exc:
            raise RuntimeError("new source upload failed, HTTP " + str(exc.code)) from None
        # Official UploadResponse uses `hash` for the file UUID.
        file_id = str(uuid.UUID(uploaded["hash"]))
        version, _ = api.call("POST", "/api/v2/organizations/" + old["job"]["organization_id"] + "/templateversions",
            {"template_id": TEMPLATE, "name": VERSION_NAME_PREFIX + uuid.uuid4().hex[:8], "storage_method": "file",
             "file_id": file_id, "provisioner": "terraform", "user_variable_values": values}, expected=(201,))
        prepared = {"template_id": TEMPLATE, "old_version_id": OLD, "new_version_id": version["id"],
                    "file_id": file_id, "source_reused": False, "active_switched": False,
                    "source_ref": (BUNDLE / "SOURCE_REF").read_text().strip()}
        private_write(BUNDLE / "template/created.json", prepared)
        end = time.monotonic() + 180
        while time.monotonic() < end:
            version, _ = api.call("GET", "/api/v2/templateversions/" + version["id"])
            if version["job"]["status"] in ("succeeded", "failed", "canceled"):
                break
            time.sleep(1)
        if version["job"]["status"] != "succeeded":
            private_write(BUNDLE / "template/import-failed.json", version["job"])
            raise ValueError("inactive template did not import successfully; retain evidence")
        new_variables, _ = api.call("GET", "/api/v2/templateversions/" + version["id"] + "/variables")
        after, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
        if (after["active_version_id"] != OLD or version.get("template_id") != TEMPLATE
                or not same_variables(variables, new_variables)):
            raise ValueError("template identity/variables/active changed unexpectedly")
        prepared["import_succeeded"] = True
        private_write(marker, prepared)
        print(json.dumps({"inactive_template_ready": True, "new_version_id": version["id"], "active_switched": False}))


if __name__ == "__main__":
    main()

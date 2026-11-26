#!/usr/bin/env python3
"""Prepare/activate a same-template version changing only its controlled gateway input."""
import argparse
import json
import os
from pathlib import Path
import ssl
import time
import urllib.request

from common import ROOT, BASE, BUNDLE, Client, private_write, trial_support, kubeops

PACKAGE = ROOT / "target/prepare-runtime-r22k"
TEMPLATE = "68050cc3-94a0-4f31-95ba-8cefacb957fd"
OLD = "e40be3c5-4e4b-4f52-982e-3b98cd16647d"


def owner_client(token):
    client = Client(BASE, {"Coder-Session-Token": token})
    context = ssl.create_default_context(cafile=str(ROOT / "docs/coordination/executed/A1/candidate-ca.crt"))
    client.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=context), trial_support.ops.NoRedirect())
    return client


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("prepare", "activate"))
    phase = parser.parse_args().phase
    os.umask(0o077)
    if not json.loads((BUNDLE / "PLAN.json").read_text()).get("authorization"):
        raise ValueError("existing full pilot authorization is required")
    (PACKAGE / "evidence").mkdir(mode=0o700, exist_ok=True)
    marker = PACKAGE / "checks/template-prepared.json"
    with trial_support.maintenance(PACKAGE) as token:
        api = owner_client(token)
        before, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
        private_write(PACKAGE / "snapshots/template-before.json", before)
        prepared = json.loads(marker.read_text()) if marker.exists() else None
        if before["active_version_id"] not in (OLD, prepared["new_version_id"] if prepared else OLD):
            raise ValueError("active template version changed outside this update")
        old, _ = api.call("GET", "/api/v2/templateversions/" + OLD)
        variables, _ = api.call("GET", "/api/v2/templateversions/" + OLD + "/variables")
        private_write(PACKAGE / "snapshots/old-template-variables.json", variables)
        if phase == "prepare":
            if prepared is None:
                values = [{"name": v["name"], "value": v["value"]} for v in variables]
                gateway = next(v for v in values if v["name"] == "coder_public_gateway_ip")
                if gateway["value"] != "10.0.0.179":
                    raise ValueError("the previous gateway differs from the diagnosed input")
                gateway["value"] = "192.168.1.205"
                version, _ = api.call("POST", "/api/v2/organizations/" + old["job"]["organization_id"] + "/templateversions",
                    {"template_id": TEMPLATE, "name": "r22k-gateway-205", "storage_method": "file",
                     "file_id": old["job"]["file_id"], "provisioner": "terraform", "user_variable_values": values},
                    expected=(201,))
                prepared = {"template_id": TEMPLATE, "old_version_id": OLD, "new_version_id": version["id"],
                    "file_id": old["job"]["file_id"], "source_reused": True,
                    "only_variable_change": "coder_public_gateway_ip", "gateway": "192.168.1.205", "active_switched": False}
                private_write(marker, prepared)
            deadline = time.monotonic() + 240
            while time.monotonic() < deadline:
                version, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"])
                if version["job"]["status"] in ("succeeded", "failed", "canceled"):
                    break
                time.sleep(2)
            if version["job"]["status"] != "succeeded":
                private_write(PACKAGE / "checks/template-import-failure.json", version["job"])
                raise ValueError("inactive template import did not succeed; retain evidence")
            after, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
            if after["active_version_id"] != before["active_version_id"]:
                raise ValueError("inactive preparation unexpectedly changed the active version")
            new_vars, _ = api.call("GET", "/api/v2/templateversions/" + prepared["new_version_id"] + "/variables")
            old_map = {v["name"]: v["value"] for v in variables}
            new_map = {v["name"]: v["value"] for v in new_vars}
            old_map["coder_public_gateway_ip"] = "192.168.1.205"
            if new_map != old_map or version.get("template_id") != TEMPLATE:
                raise ValueError("more than the controlled gateway changed")
            prepared["import_succeeded"] = True
            private_write(marker, prepared)
            print(json.dumps(prepared), flush=True)
            return
        if not prepared or not prepared.get("import_succeeded"):
            raise ValueError("prepare the inactive version first")
        published = json.loads((PACKAGE / "checks/published.json").read_text())
        if not published.get("updated"):
            raise ValueError("publish the reviewed Runtime gateway configuration first")
        for owner in json.loads((BUNDLE / "PLAN.json").read_text())["new_coder_uuids"]:
            policy = kubeops.get("networkpolicy", "lab-runtime-workspace", "coder-u-" + owner)
            ip_rules = [(peer["ipBlock"]["cidr"], rule["ports"]) for rule in policy["spec"]["egress"]
                        for peer in rule.get("to", []) if "ipBlock" in peer]
            if ip_rules != [("192.168.1.205/32", [{"port": 443, "protocol": "TCP"}])]:
                raise ValueError("new Runtime gateway policy has not reconciled")
        api.call("PATCH", "/api/v2/templates/" + TEMPLATE + "/versions", {"id": prepared["new_version_id"]})
        after, _ = api.call("GET", "/api/v2/templates/" + TEMPLATE)
        if after["active_version_id"] != prepared["new_version_id"] or after["name"] != before["name"]:
            raise ValueError("template activation did not match the prepared update")
        prepared["active_switched"] = True
        private_write(PACKAGE / "checks/template-activated.json", prepared)
        print(json.dumps({"template_activated": True, "template_version_id": prepared["new_version_id"]}), flush=True)


if __name__ == "__main__":
    main()

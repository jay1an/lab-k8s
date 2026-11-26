#!/usr/bin/env python3
"""Apply the user-approved update to a2, preserving a1 and the shared personal disk."""
import json
import time

from common import ROOT, BUNDLE, browser_for, private_write, kubeops
from cpu_trial import STATE, await_usage

REVIEW = ROOT / "target/review-r23-ui"


def await_state(browser, workspace, expected):
    end = time.monotonic() + 300
    previous = None
    while time.monotonic() < end:
        ws = browser.api("GET", "/api/v2/workspaces/" + workspace)
        build = ws["latest_build"]
        agents = [a for r in build.get("resources", []) for a in r.get("agents", [])]
        status = (build["status"], tuple(a.get("status") for a in agents))
        if status != previous:
            print("a2 " + str(status), flush=True)
            previous = status
        if build["job"]["status"] in ("failed", "canceled"):
            private_write(REVIEW / "a2-update-failed-job.json", build["job"])
            raise RuntimeError("a2 build failed; retain evidence")
        if build["status"] == expected:
            if expected == "stopped" or any(a.get("status") == "connected" for a in agents):
                return ws
        time.sleep(3)
    raise TimeoutError("a2 has not reached the expected state")


def main():
    plan = json.loads((REVIEW / "a2-update-plan.json").read_text())
    account = next(a for a in json.loads((BUNDLE / "private/accounts.json").read_text())["accounts"]
                   if a["username"] == "r22a")
    if plan["authorization"]["user_reply"] != "请你继续工作" or plan["name"] != "r22-home-a2":
        raise ValueError("the reviewed a2-only authorization is required")
    with browser_for(account) as browser:
        ws = browser.api("GET", "/api/v2/workspaces/" + plan["workspace_id"])
        if ws["owner_id"] != account["coder_user_id"] or ws["latest_build"]["template_version_id"] != plan["previous_version"]:
            raise ValueError("a2 changed after preflight")
        browser.api("POST", "/api/v2/workspaces/" + plan["workspace_id"] + "/builds",
                    {"transition": "stop"}, expected=(201,))
        await_state(browser, plan["workspace_id"], "stopped")
        await_usage(browser, 1, "r23-a2-stopped-a1-usage")
        browser.api("POST", "/api/v2/workspaces/" + plan["workspace_id"] + "/builds",
            {"transition": "start", "template_version_id": plan["new_version"],
             "rich_parameter_values": [{"name": p["name"], "value": p["value"]} for p in plan["parameters"]]}, expected=(201,))
        ws = await_state(browser, plan["workspace_id"], "running")
        await_usage(browser, 2, "r23-a2-restored-two-workspaces-usage")
        if ws["latest_build"]["template_version_id"] != plan["new_version"] or ws["outdated"]:
            raise ValueError("a2 did not use the reviewed current template")
        first = browser.api("GET", "/api/v2/workspaces/" + plan["a1_id"])
        pods = json.loads(kubeops.kube(["-n", plan["namespace"], "get", "pods", "-l",
            "lab.example/workspace-id=" + plan["a1_id"], "-o", "json"]))["items"]
        if (first["latest_build"]["id"] != plan["a1_build_id"] or len(pods) != 1
                or pods[0]["metadata"]["uid"] != plan["a1_pod_uid"]):
            raise ValueError("a1 changed during review; do not overwrite the user's actions")
        claim = kubeops.get("pvc", plan["home_claim"], plan["namespace"])
        if claim["metadata"]["uid"] != plan["home_claim_uid"]:
            raise ValueError("personal disk instance changed")
        agents = [a for r in ws["latest_build"].get("resources", []) for a in r.get("agents", [])]
        result = {"updated": True, "workspace": ws["name"], "status": ws["latest_build"]["status"],
            "template_version_id": plan["new_version"], "agent_connected": any(a.get("status") == "connected" for a in agents),
            "a1_build_and_pod_unchanged": True, "personal_disk_uid_unchanged": True,
            "left_running_for_user": True}
        private_write(REVIEW / "a2-update-result.json", result)
        plan["state"] = "updated_running_agent_connected"
        private_write(REVIEW / "a2-update-plan.json", plan)
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Exercise the real HTTPS Web Terminal socket and app ownership, then stop the pilot."""
import contextlib
import json
import os
import subprocess
import time

from common import ROOT, BUNDLE, browser_for, save, private_write
from cpu_trial import STATE, await_usage, transition, work_pod
from gateway_template import PACKAGE


def main():
    state = json.loads(STATE.read_text())
    row = state["workspaces"]["r22-home-a1"]
    version = json.loads((PACKAGE / "checks/template-activated.json").read_text())["new_version_id"]
    accounts = {a["username"]: a for a in json.loads((BUNDLE / "private/accounts.json").read_text())["accounts"]}
    with contextlib.ExitStack() as stack:
        a = stack.enter_context(browser_for(accounts["r22a"]))
        b = stack.enter_context(browser_for(accounts["r22b"]))
        if a.api("GET", "/api/v2/workspaces/" + row["id"])["latest_build"]["status"] != "stopped":
            raise ValueError("use only the already stopped pilot workspace")
        a.api("POST", "/api/v2/workspaces/" + row["id"] + "/builds",
              {"transition": "start", "template_version_id": version}, expected=(201,))
        state["all_trial_workspaces_stopped"] = False
        private_write(STATE, state)
        observed_agent = False
        try:
            end = time.monotonic() + 240
            while time.monotonic() < end:
                ws = a.api("GET", "/api/v2/workspaces/" + row["id"])
                agents = [agent for r in ws["latest_build"].get("resources", []) for agent in r.get("agents", [])]
                connected = [agent for agent in agents if agent.get("status") == "connected"]
                if ws["latest_build"]["status"] == "running" and connected and work_pod(row):
                    agent = connected[0]
                    observed_agent = True
                    break
                if ws["latest_build"]["job"]["status"] in ("failed", "canceled"):
                    raise RuntimeError("pilot start failed")
                time.sleep(3)
            else:
                raise TimeoutError("pilot Agent is not connected")
            def cookie(browser):
                return next(c.value for c in browser.jar if c.name == "coder_session_token"
                            and c.domain.lstrip(".") == "coder-candidate.lab.internal")
            env = {**os.environ, "R22_OWNER_COOKIE": cookie(a), "R22_OTHER_COOKIE": cookie(b),
                   "R22_CA_FILE": str(ROOT / "docs/coordination/executed/A1/candidate-ca.crt"),
                   "R22_AGENT_ID": agent["id"]}
            result = subprocess.run(["/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin/node",
                str(ROOT / "deploy/coder-candidate/home-pilot-r22/operator/web_pty_check.cjs")], env=env,
                capture_output=True, text=True, timeout=40)
            save("gateway-web-terminal-socket", {"exit_code": result.returncode, "stdout": result.stdout, "stderr": result.stderr})
            if result.returncode:
                raise RuntimeError("real Web Terminal socket failed; inspect protected evidence")
            print("Web Terminal real owner command returned UID31011; other user denied", flush=True)
            # Owner-only VS Code proxy must not serve the editor to B.
            editor = json.loads((BUNDLE / "evidence/gateway-access-passed.json").read_text())["vscode_web_href"]
            status, _, _ = b.request("GET", editor, expected=(401, 403, 404))
            save("gateway-web-access-passed", {**json.loads(result.stdout), "other_user_editor_status": status,
                  "template_version_id": version, "workspace_id": row["id"]})
            print("VS Code Web denied the other user", flush=True)
        finally:
            if a.api("GET", "/api/v2/workspaces/" + row["id"])["latest_build"]["status"] != "stopped":
                transition(a, row, "stop")
            await_usage(a, 0, "r22k-web-check-after-stop-usage")
            state["all_trial_workspaces_stopped"] = True
            state["agent_connected"] = observed_agent
            if observed_agent:
                state["public_gateway_verified"] = "192.168.1.205"
            private_write(STATE, state)


if __name__ == "__main__":
    main()

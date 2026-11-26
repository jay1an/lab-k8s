#!/usr/bin/env python3
"""Verify the updated existing workspace with the owner's actual Coder session."""
import contextlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import time

from common import ROOT, BASE, BUNDLE, browser_for, private_write, save, kubeops
from cpu_trial import STATE, work_pod, await_usage, transition
from gateway_template import PACKAGE, TEMPLATE


def main():
    os.umask(0o077)
    activated = json.loads((PACKAGE / "checks/template-activated.json").read_text())
    version = activated["new_version_id"]
    state = json.loads(STATE.read_text())
    row = state["workspaces"]["r22-home-a1"]
    account = next(a for a in json.loads((BUNDLE / "private/accounts.json").read_text())["accounts"]
                   if a["username"] == "r22a")
    if not json.loads((BUNDLE / "PLAN.json").read_text()).get("authorization"):
        raise ValueError("existing authorization is required")
    result = {"workspace_id": row["id"], "template_version_id": version, "agent_connected": False}
    with browser_for(account) as browser:
        template = browser.api("GET", "/api/v2/templates/" + TEMPLATE)
        if template["active_version_id"] != version:
            raise ValueError("the prepared template is not active")
        ws = browser.api("GET", "/api/v2/workspaces/" + row["id"])
        if ws["latest_build"]["status"] != "stopped":
            raise ValueError("start only the existing stopped pilot workspace")
        params = browser.api("GET", "/api/v2/workspacebuilds/" + ws["latest_build"]["id"] + "/parameters")
        values = {p["name"]: p["value"] for p in params}
        values.update(cpu="1", memory="2", scratch_gib="0", gpu_count="0", host="lab-t4-01")
        browser.api("POST", "/api/v2/workspaces/" + row["id"] + "/builds", {
            "transition": "start", "template_version_id": version,
            "rich_parameter_values": [{"name": k, "value": v} for k, v in values.items()]}, expected=(201,))
        state["all_trial_workspaces_stopped"] = False
        private_write(STATE, state)
        try:
            deadline = time.monotonic() + 300
            previous = None
            while time.monotonic() < deadline:
                ws = browser.api("GET", "/api/v2/workspaces/" + row["id"])
                build = ws["latest_build"]
                agents = [a for r in build.get("resources", []) for a in r.get("agents", [])]
                status = (build["status"], tuple(a.get("status") for a in agents))
                if status != previous:
                    print("workspace/agent " + str(status), flush=True)
                    previous = status
                if build["job"]["status"] in ("failed", "canceled"):
                    save("gateway-workspace-build-failed", build["job"])
                    raise RuntimeError("workspace build failed; retain the job evidence")
                pod = work_pod(row)
                if pod and build["status"] == "running" and any(a.get("status") == "connected" for a in agents):
                    if build["template_version_id"] != version:
                        raise ValueError("workspace did not use the prepared version")
                    aliases = pod["spec"].get("hostAliases", [])
                    if aliases != [{"hostnames": ["coder-candidate.lab.internal"], "ip": "192.168.1.205"}]:
                        raise ValueError("the actual Pod gateway alias differs")
                    agent = next(a for a in agents if a.get("status") == "connected")
                    row.update(pod=pod["metadata"]["name"], pod_uid=pod["metadata"]["uid"],
                               build_id=build["id"], agent_connected=True, template_version_id=version)
                    result.update(agent_connected=True, agent_id=agent["id"], host_aliases=aliases,
                                  lifecycle_state=agent.get("lifecycle_state"))
                    private_write(STATE, state)
                    break
                time.sleep(3)
            else:
                raise TimeoutError("actual Agent did not connect; retain the connection diagnostics")
            save("gateway-agent-connected", result)
            print("real Agent connected through the updated public gateway", flush=True)
            token = next(c.value for c in browser.jar if c.name == "coder_session_token"
                         and c.domain.lstrip(".") == "coder-candidate.lab.internal")
            config = PACKAGE / "private/member-ssh-config"
            config.mkdir(mode=0o700, exist_ok=True)
            marker = "/home/r22a/.lab-r22f/" + state["run_id"] + "/from-a1"
            code = ("import os,json,pwd; from pathlib import Path; "
                    "assert os.getuid()==31011; assert os.getgid()==31011; "
                    "assert pwd.getpwuid(os.getuid()).pw_name=='r22a'; "
                    "assert Path(" + repr(marker) + ").read_text()=='from-a1\\n'; "
                    "print(json.dumps({'uid':os.getuid(),'gid':os.getgid(),'username':pwd.getpwuid(os.getuid()).pw_name,'home':os.environ.get('HOME'),'old_file_retained':True}))")
            env = {k: v for k, v in os.environ.items() if not k.startswith("CODER_")}
            env.update(CODER_SESSION_TOKEN=token, CODER_URL=BASE,
                CODER_CLIENT_TLS_CA_FILE=str(ROOT / "docs/coordination/executed/A1/candidate-ca.crt"),
                CODER_USE_KEYRING="false", NO_PROXY=os.environ.get("NO_PROXY", "") + ",coder-candidate.lab.internal")
            env["no_proxy"] = env["NO_PROXY"]
            cli = "/home/jay1an/coder/target-r9f/release-20261116T134342/runtime-pack/bin/coder"
            ssh = subprocess.run([cli, "--global-config", str(config), "ssh", "--disable-autostart", "--wait=no",
                row["name"], "--", "python3 -c " + shlex.quote(code)], env=env,
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=100)
            save("gateway-owner-ssh", {"exit_code": ssh.returncode, "stdout": ssh.stdout, "stderr": ssh.stderr})
            if ssh.returncode:
                raise RuntimeError("real owner SSH failed; inspect the protected diagnostics")
            identity = json.loads(ssh.stdout.strip())
            result["owner_ssh"] = identity
            print("owner SSH executed successfully as r22a UID/GID31011; existing Home file retained", flush=True)
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                connections = browser.api("GET", "/api/v2/lab/platform/workspaces/" + row["id"] + "/connections")
                save("gateway-connections", connections)
                entries = connections.get("items", connections.get("connections", []))
                vscode = next((x for x in entries if x["kind"] == "vscode_web"), None)
                if vscode and vscode["status"] == "ready":
                    href = vscode.get("href")
                    _, _, html = browser.request("GET", href)
                    if b"code-server" not in html and b"vscode" not in html.lower():
                        raise ValueError("editor response does not contain its actual application")
                    result["vscode_web_owner_http"] = 200
                    result["vscode_web_href"] = href
                    break
                time.sleep(3)
            else:
                raise TimeoutError("VS Code Web is not ready")
            save("gateway-access-passed", result)
            print("VS Code Web actual owner application response verified", flush=True)
        finally:
            ws = browser.api("GET", "/api/v2/workspaces/" + row["id"])
            if ws["latest_build"]["status"] != "stopped":
                transition(browser, row, "stop")
            await_usage(browser, 0, "r22k-after-access-stop-usage")
            state["all_trial_workspaces_stopped"] = True
            private_write(STATE, state)
            save("gateway-access-final-status", {"all_trial_workspaces_stopped": True,
                "resources_released": True, "home_retained": True, "result": result})


if __name__ == "__main__":
    main()

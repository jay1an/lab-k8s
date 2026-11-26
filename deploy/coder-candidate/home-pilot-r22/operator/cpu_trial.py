#!/usr/bin/env python3
"""Use the two approved members' normal Coder sessions for the CPU pilot."""
import argparse
import contextlib
import json
import time
import uuid

from common import BUNDLE, browser_for, save, private_write, kubeops
from activate_homes import preserve

TEMPLATE = "68050cc3-94a0-4f31-95ba-8cefacb957fd"
VERSION = "e40be3c5-4e4b-4f52-982e-3b98cd16647d"
STATE = BUNDLE / "evidence/cpu-trial-state.json"
SPECS = [("r22a", "r22-home-a1", "lab-t4-01"),
         ("r22a", "r22-home-a2", "lab-t4-02"),
         ("r22b", "r22-home-b1", "lab-t4-02")]


def work_pod(row):
    items = json.loads(kubeops.kube(["-n", row["namespace"], "get", "pods", "-l",
        "lab.example/workspace-id=" + row["id"], "-o", "json"]))["items"]
    ready = [p for p in items if not p["metadata"].get("deletionTimestamp") and any(
        c["type"] == "Ready" and c["status"] == "True" for c in p["status"].get("conditions", []))]
    return ready[0] if len(ready) == 1 else None


def await_workspace(browser, row, running=True, timeout=300, require_agent=True):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        ws = browser.api("GET", "/api/v2/workspaces/" + row["id"])
        build = ws["latest_build"]
        job = build["job"]
        status = build["status"]
        if status != last:
            print(row["name"] + " " + status, flush=True)
            last = status
        if job["status"] in ("failed", "canceled"):
            save(row["name"] + "-build-error", build)
            raise RuntimeError(row["name"] + " build " + job["status"] + "; inspect private build evidence")
        if not running and status == "stopped":
            row["last_stop_build"] = build["id"]
            return
        if running and status == "running":
            if build["template_version_id"] != VERSION:
                raise ValueError("workspace used a different approved template version")
            pod = work_pod(row)
            agents = [a for r in build.get("resources", []) for a in r.get("agents", [])]
            connected = any(a.get("status") == "connected" for a in agents)
            if pod and (connected or not require_agent):
                if pod["spec"]["nodeName"] != row["node"]:
                    raise ValueError("workspace was scheduled to an unexpected compute node")
                home = [v["persistentVolumeClaim"]["claimName"] for v in pod["spec"]["volumes"]
                        if "persistentVolumeClaim" in v]
                if home != ["home-" + row["owner"].replace("-", "")]:
                    raise ValueError("workspace did not mount exactly its own Home")
                row.update(build_id=build["id"], pod=pod["metadata"]["name"],
                           pod_uid=pod["metadata"]["uid"], home_claim=home[0], agent_connected=connected)
                return
        time.sleep(3)
    raise TimeoutError(row["name"] + " not ready; retain it for inspection")


def exec_python(row, code):
    return kubeops.kube(["-n", row["namespace"], "exec", row["pod"], "-c", "dev", "--",
                         "python3", "-c", code], timeout=35)


def await_usage(browser, count, evidence):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        usage = browser.api("GET", "/api/v2/lab/platform/me")["usage"]
        totals = {k: usage["usage"][k] + usage["reserved"][k]
                  for k in ("workspaces", "cpu_millicores", "memory_bytes")}
        if totals == {"workspaces": count, "cpu_millicores": count * 1000,
                      "memory_bytes": count * (2 << 30)}:
            save(evidence, usage)
            return
        time.sleep(3)
    raise TimeoutError("actual ledger usage did not reach the expected workspace count")


def create(sessions, state, accounts, require_agent=True):
    for username, name, node in SPECS:
        browser = sessions[username]
        account = accounts[username]
        if browser.api("GET", "/api/v2/lab/platform/me/home")["status"] != "READY":
            raise ValueError("both existing Homes must be actually READY")
        template = browser.api("GET", "/api/v2/templates/" + TEMPLATE)
        if template["active_version_id"] != VERSION:
            raise ValueError("approved CPU template version changed")
        params = browser.api("GET", "/api/v2/templateversions/" + VERSION + "/rich-parameters")
        values = {p["name"]: p.get("default_value", "") for p in params}
        values.update(cpu="1", memory="2", scratch_gib="0", gpu_count="0", host=node)
        if name not in state["workspaces"]:
            # Never adopt another run's similarly named workspace.
            browser.api("GET", "/api/v2/users/" + account["coder_user_id"] + "/workspace/" + name,
                        expected=(404,))
            ws = browser.api("POST", "/api/v2/users/" + account["coder_user_id"] + "/workspaces",
                {"template_id": TEMPLATE, "name": name,
                 "rich_parameter_values": [{"name": k, "value": v} for k, v in values.items()]},
                expected=(201,))
            state["workspaces"][name] = {"id": ws["id"], "name": name, "username": username,
                "owner": account["coder_user_id"], "namespace": "coder-u-" + account["coder_user_id"],
                "node": node, "uid": account["uid"], "gid": account["gid"]}
            private_write(STATE, state)
        row = state["workspaces"][name]
        await_workspace(browser, row, require_agent=require_agent)
        private_write(STATE, state)
    await_usage(sessions["r22a"], 2, "r22a-two-workspace-usage")
    await_usage(sessions["r22b"], 1, "r22b-one-workspace-usage")


def io(sessions, state):
    a1, a2, b = [state["workspaces"][s[1]] for s in SPECS]
    for row in (a1, a2, b):
        if work_pod(row) is None:
            raise ValueError("trial workspace is not ready")
    for row, marker in ((a1, "from-a1"), (a2, "from-a2"), (b, "from-b")):
        directory = "/home/" + row["username"] + "/.lab-r22f/" + state["run_id"]
        code = ("import os,json; from pathlib import Path; p=Path(" + repr(directory) + "); "
                "p.mkdir(parents=True,exist_ok=True,mode=0o700); f=(p/" + repr(marker) + ").open('w'); "
                "f.write(" + repr(marker + "\n") + "); f.flush(); os.fsync(f.fileno()); f.close(); "
                "st=(p/" + repr(marker) + ").stat(); assert (os.getuid(),st.st_uid,st.st_gid)==" +
                repr((row["uid"], row["uid"], row["gid"])) + "; print(json.dumps({'uid':os.getuid(),'owner':st.st_uid,'gid':st.st_gid}))")
        identity = json.loads(exec_python(row, code))
        save(row["name"] + "-file-identity", identity)
    for row, marker in ((a1, "from-a2"), (a2, "from-a1")):
        path = "/home/r22a/.lab-r22f/" + state["run_id"] + "/" + marker
        exec_python(row, "from pathlib import Path; assert Path(" + repr(path) + ").read_text()==" + repr(marker + "\n"))
    sessions["r22b"].api("GET", "/api/v2/workspaces/" + a1["id"], expected=(404,))
    sessions["r22b"].api("GET", "/api/v2/lab/platform/admin/users/" + a1["owner"] + "/home", expected=(403,))
    state["shared_io"] = {"bidirectional": True, "nodes": [a1["node"], a2["node"]],
                          "b_own_io": True, "b_coder_cross_owner": 404, "b_admin_home": 403}
    private_write(STATE, state)
    print("cross-node shared Home, POSIX identities and B own IO/API isolation passed", flush=True)


def transition(browser, row, action, require_agent=True):
    browser.api("POST", "/api/v2/workspaces/" + row["id"] + "/builds",
                {"transition": action}, expected=(201,))
    await_workspace(browser, row, running=action == "start", require_agent=require_agent)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("create", "create-storage-only", "io", "cycle", "cycle-storage-only", "stop"))
    phase = parser.parse_args().phase
    plan = json.loads((BUNDLE / "PLAN.json").read_text())
    if not plan.get("authorization") or not (BUNDLE / "evidence/homes-ready.json").exists():
        raise ValueError("existing authorization and real Home readiness are required")
    accounts = {a["username"]: a for a in json.loads((BUNDLE / "private/accounts.json").read_text())["accounts"]}
    if set(accounts) != {"r22a", "r22b"}:
        raise ValueError("only the two approved pilot members may be used")
    state = json.loads(STATE.read_text()) if STATE.exists() else {"run_id": uuid.uuid4().hex[:12], "workspaces": {}}
    with contextlib.ExitStack() as stack:
        sessions = {u: stack.enter_context(browser_for(a)) for u, a in accounts.items()}
        if phase.startswith("create"):
            state["storage_only"] = phase == "create-storage-only"
            create(sessions, state, accounts, require_agent=not state["storage_only"])
        elif phase == "io":
            io(sessions, state)
        elif phase.startswith("cycle"):
            row = state["workspaces"][SPECS[0][1]]
            old_uid = row["pod_uid"]
            transition(sessions["r22a"], row, "stop")
            if work_pod(row):
                raise ValueError("stopped workspace still has a ready Pod")
            await_usage(sessions["r22a"], 1, "r22a-after-one-stop-usage")
            transition(sessions["r22a"], row, "start", require_agent=phase == "cycle")
            await_usage(sessions["r22a"], 2, "r22a-after-restart-usage")
            if row["pod_uid"] == old_uid:
                raise ValueError("start did not create a new Pod instance")
            path = "/home/r22a/.lab-r22f/" + state["run_id"] + "/from-a1"
            exec_python(row, "from pathlib import Path; assert Path(" + repr(path) + ").read_text()=='from-a1\\n'")
            state["stop_start_preserved_home"] = True
        else:
            for row in state["workspaces"].values():
                ws = sessions[row["username"]].api("GET", "/api/v2/workspaces/" + row["id"])
                if ws["latest_build"]["status"] != "stopped":
                    transition(sessions[row["username"]], row, "stop")
            for username in sessions:
                await_usage(sessions[username], 0, username + "-all-stopped-usage")
            state["all_trial_workspaces_stopped"] = True
        private_write(STATE, state)
    preserve(plan)


if __name__ == "__main__":
    main()

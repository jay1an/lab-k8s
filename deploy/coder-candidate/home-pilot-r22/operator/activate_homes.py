#!/usr/bin/env python3
"""Apply the approved new-owner scope and initialize only the two new Homes."""
import copy
import json
import os
import subprocess
from pathlib import Path
from common import (ROOT, BUNDLE, BASE, browser_for, old_admin, internal_storage,
                    private_write, save, wait, kubeops, Client, secret)


def cluster(kind, name):
    return json.loads(kubeops.kube(["get", kind, name, "-o", "json"]))


def at(obj, path):
    value = obj
    for part in path.strip("/").split("/"):
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def patch(kind, name, obj, changes, namespace=None):
    body = [{"op": "test", "path": "/metadata/uid", "value": obj["metadata"]["uid"]},
            {"op": "test", "path": "/metadata/resourceVersion", "value": obj["metadata"]["resourceVersion"]}, *changes]
    kubeops.kube((["-n", namespace] if namespace else []) +
                 ["patch", kind, name, "--type=json", "-p", json.dumps(body)])


def preserve(plan):
    for row in plan["preserved_claims"]:
        obj = kubeops.get("pvc", row["name"], row["namespace"])
        if obj["metadata"]["uid"] != row["uid"] or obj["spec"] != row["spec"]:
            raise ValueError("a pre-existing claim changed")
    default = kubeops.get("backuptargets.longhorn.io", "default", "longhorn-system")
    if default["spec"]["backupTargetURL"] != "nfs://192.168.1.205:/data/lab-longhorn-backup":
        raise ValueError("old default target changed")


def scope(plan, accounts):
    directory = BUNDLE / "deploy/actual-owner-union"
    exports = BUNDLE / "actual-snapshots"
    old = plan["old_owners"]
    added = [a["coder_user_id"] for a in accounts]
    objects = [("validatingwebhookconfiguration", "lab-runtime-workspace", "webhook.yaml", "webhook-patch.json"),
               ("validatingadmissionpolicy", "lab-runtime-static-pod", "static-pod.yaml", "static-pod-patch.json"),
               ("validatingadmissionpolicy", "lab-runtime-static-workload", "static-workload.yaml", "static-workload-patch.json")]
    if not (directory / "verified-owner-ids.json").exists():
        exports.mkdir(mode=0o700, exist_ok=True)
        for kind, name, file, _ in objects:
            private_write(exports / file, cluster(kind, name))
        cmd = ["python3", str(ROOT / "deploy/coder-candidate/home-pilot-r22/bin/render-selector-union.py"),
               "--snapshot", str(exports), "--old-owners", ",".join(old),
               "--new-owners", ",".join(added), "--out", str(directory)]
        r = subprocess.run(cmd, text=True, capture_output=True, check=True)
        rendered = json.loads(r.stdout)
        if rendered["scope_count"] != 5:
            raise ValueError("missing an admission scope")
        private_write(directory / "verified-owner-ids.json", {"old": old, "added": added})
    marker = json.loads((directory / "verified-owner-ids.json").read_text())
    if marker != {"old": old, "added": added}:
        raise ValueError("rendered owner identities differ")
    for kind, name, file, patch_file in objects:
        obj = cluster(kind, name)
        original = json.loads((exports / file).read_text())
        changes = json.loads((directory / patch_file).read_text())
        for item in changes:
            if at(obj, item["path"]) not in (at(original, item["path"]), item["value"]):
                raise ValueError("live selector drifted outside this owner append")
        if any(at(obj, item["path"]) != item["value"] for item in changes):
            patch(kind, name, obj, changes)
        obj = cluster(kind, name)
        if any(at(obj, item["path"]) != item["value"] for item in changes):
            raise ValueError("admission selector was not applied")
    deployment = kubeops.get("deployment", "lab-runtime", "lab-runtime-system")
    containers = deployment["spec"]["template"]["spec"]["containers"]
    index = next(i for i, c in enumerate(containers) if c["name"] == "lab-runtime")
    args = list(containers[index]["args"])
    pos = next(i for i, arg in enumerate(args) if arg.startswith("--pilot-owners="))
    current = args[pos].split("=", 1)[1].split(",")
    if current != old + added:
        if current != old:
            raise ValueError("Runtime owner list drifted")
        args[pos] = "--pilot-owners=" + ",".join(old + added)
        patch("deployment", "lab-runtime", deployment,
              [{"op": "replace", "path": f"/spec/template/spec/containers/{index}/args", "value": args}],
              "lab-runtime-system")
    deployment = kubeops.get("deployment", "lab-runtime", "lab-runtime-system")
    containers = deployment["spec"]["template"]["spec"]["containers"]
    idx = next(i for i, c in enumerate(containers) if c["name"] == "lab-runtime")
    if not any(e["name"] == "POD_NAME" for e in containers[idx].get("env", [])):
        env = list(containers[idx].get("env", [])) + [{"name": "POD_NAME", "valueFrom": {"fieldRef": {"apiVersion": "v1", "fieldPath": "metadata.name"}}}]
        patch("deployment", "lab-runtime", deployment,
              [{"op": "replace", "path": f"/spec/template/spec/containers/{idx}/env", "value": env}], "lab-runtime-system")
    kubeops.kube(["--request-timeout=0", "-n", "lab-runtime-system", "rollout", "status",
                  "deployment/lab-runtime", "--timeout=150s"], timeout=160)
    save("actual-owner-union", {"old": old, "added": added, "selector_count": 5, "applied": True})


def configure_class_and_target(plan):
    desired = json.loads((BUNDLE / "deploy/home-class.json").read_text())
    name = "lab-home-longhorn"
    exists = kubeops.kube(["get", "storageclass", name, "--ignore-not-found", "-o", "name"]).strip()
    if exists:
        live = cluster("storageclass", name)
        if live.get("parameters") != desired["parameters"]:
            if live["metadata"]["uid"] != plan["formal_class_old_uid"]:
                raise ValueError("Home class identity changed outside this trial")
            private_write(BUNDLE / "evidence/formal-class-before.json", live)
            kubeops.kube(["delete", "storageclass", name, "--wait=true"])
            save("formal-class-delete", {"old_uid": live["metadata"]["uid"]})
            exists = False
    if not exists:
        if not (BUNDLE / "evidence/formal-class-delete.json").exists():
            raise ValueError("missing class without our deletion evidence")
        # JSON is supplied through stdin, never apply an immutable parameter patch.
        r = subprocess.run(["kubectl", "--request-timeout=12s", "create", "-f", "-"],
            env=kubeops.ENV, input=json.dumps(desired), text=True, capture_output=True, check=True, timeout=25)
    actual = cluster("storageclass", name)
    if actual.get("parameters") != desired["parameters"] or actual["reclaimPolicy"] != "Retain":
        raise ValueError("new Home class parameters differ")
    save("formal-class-after", {"uid": actual["metadata"]["uid"], "parameters": actual["parameters"]})
    deployment = kubeops.get("deployment", "lab-policy", "lab-policy")
    containers = deployment["spec"]["template"]["spec"]["containers"]
    index = next(i for i, c in enumerate(containers) if c["name"] == "lab-policy")
    env = containers[index]["env"]
    pos = next(i for i, e in enumerate(env) if e["name"] == "LAB_HOME_BACKUP_TARGET")
    current = env[pos].get("value")
    if current not in ("nfs://192.168.1.205:/data/lab-longhorn-backup", plan["nas_url"]):
        raise ValueError("Policy backup target drifted")
    if current != plan["nas_url"]:
        patch("deployment", "lab-policy", deployment,
              [{"op": "replace", "path": f"/spec/template/spec/containers/{index}/env/{pos}/value", "value": plan["nas_url"]}], "lab-policy")
    kubeops.kube(["--request-timeout=0", "-n", "lab-policy", "rollout", "status",
                  "deployment/lab-policy", "--timeout=150s"], timeout=160)


def main():
    os.umask(0o077)
    plan = json.loads((BUNDLE / "PLAN.json").read_text())
    if not plan.get("authorization") or not (BUNDLE / "evidence/new-members-oidc.json").exists():
        raise ValueError("authorization and actual OIDC evidence are required")
    accounts = json.loads((BUNDLE / "private/accounts.json").read_text())["accounts"]
    data = json.loads((BUNDLE / "input-unified.template.json").read_text())
    data["status"] = "READY-FOR-EXECUTION"
    data["admin"]["coder_user_id"] = old_admin()["coder_user_id"]
    for account in accounts:
        data["members"][account["alias"]].update({k: account[k] for k in
            ("coder_user_id", "username", "linux_username", "uid", "gid")})
    private_write(BUNDLE / "actual-inputs.json", data)
    for script in [ROOT / "services/lab-policy/scripts/pilot/r22-preflight.py",
                   ROOT / "deploy/coder-candidate/home-pilot-r22/bin/preflight.py"]:
        subprocess.run(["python3", str(script), str(BUNDLE / "actual-inputs.json")],
                       text=True, capture_output=True, check=True)
    preserve(plan)
    print("appending actual owners to five admission scopes and Runtime", flush=True)
    scope(plan, accounts)
    print("selecting NAS for new Home volumes only", flush=True)
    configure_class_and_target(plan)
    storage = internal_storage()
    runtime = Client(storage.origin, {"Authorization": "Bearer " + secret("lab-runtime-system", "lab-runtime-policy-token", "token")})
    with browser_for(old_admin(), admin=True) as admin:
        for a in accounts:
            member = data["members"][a["alias"]]
            owner = a["coder_user_id"]
            admin.api("PATCH", "/api/v2/lab/platform/admin/users/" + owner,
                      {"reason": "approved R22F two-member trial", "limits": member["budget"]})
            storage.call("POST", "/internal/v1/storage/home/identities", {
                "owner_id": owner, "uid": a["uid"], "gid": a["gid"], "linux_username": a["linux_username"]}, expected=(201,))
            ns = "coder-u-" + owner
            def namespace_ready():
                desired, _ = runtime.call("GET", "/internal/v1/runtime/desired-state")
                return any(u["user_id"] == owner and u.get("namespace_ready") for u in desired["users"])
            wait(namespace_ready)
            path = BUNDLE / "evidence" / (a["username"] + "-home-request.json")
            if not path.exists():
                home = admin.api("POST", "/api/v2/lab/platform/admin/users/" + owner + "/home",
                                 member["home"], expected=(202,))
                private_write(path, home)
            print(a["username"] + " Home requested through the admin API", flush=True)
        results = []
        for a in accounts:
            def ready():
                home = admin.api("GET", "/api/v2/lab/platform/admin/users/" + a["coder_user_id"] + "/home")
                save(a["username"] + "-home-latest", home)
                if home.get("status") == "FAILED":
                    raise ValueError(a["username"] + " Home failed; inspect its recorded last_error")
                return home if home.get("status") == "READY" else None
            home = wait(ready, timeout=900)
            owner = a["coder_user_id"]
            claim = kubeops.get("pvc", "home-" + owner.replace("-", ""), "coder-u-" + owner)
            pv = cluster("pv", claim["spec"]["volumeName"])
            volume = kubeops.get("volumes.longhorn.io", pv["spec"]["csi"]["volumeHandle"], "longhorn-system")
            if volume["spec"].get("backupTargetName") != "nas-main":
                raise ValueError("new Home did not select the NAS")
            results.append({"username": a["username"], "owner": owner, "home": home,
                            "claim_uid": claim["metadata"]["uid"], "volume": volume["metadata"]["name"],
                            "backup_target_name": "nas-main"})
            print(a["username"] + " Home READY with real NAS-targeted volume", flush=True)
    preserve(plan)
    save("homes-ready", {"homes": results, "old_claims_preserved": True})
    plan["state"] = "two_real_homes_ready_pending_workspace_checks"
    private_write(BUNDLE / "PLAN.json", plan)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        save("home-wait-client-stopped", {"data_preserved": True, "reason": "operator wait stopped; backend task remains under normal lease"})
        raise SystemExit(130) from None
    except Exception as exc:
        save("home-phase-failure", {"type": type(exc).__name__, "error": str(exc)})
        print("Home activation stopped: " + str(exc), flush=True)
        raise SystemExit(1) from None

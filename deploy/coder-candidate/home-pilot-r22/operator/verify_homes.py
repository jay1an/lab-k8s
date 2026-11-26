#!/usr/bin/env python3
"""Observe existing approved Home tasks; never create or mark a Home ready."""
import json
import time

from common import (BUNDLE, browser_for, old_admin, internal_storage, Client,
                    secret, kubeops, save, private_write)
from activate_homes import preserve, cluster


def main():
    plan = json.loads((BUNDLE / "PLAN.json").read_text())
    accounts = json.loads((BUNDLE / "private/accounts.json").read_text())["accounts"]
    if not plan.get("authorization"):
        raise ValueError("existing pilot authorization is required")
    preserve(plan)
    runtime = Client(internal_storage().origin, {
        "Authorization": "Bearer " + secret("lab-runtime-system", "lab-runtime-policy-token", "token")})
    seen = set()
    results = {}
    deadline = time.monotonic() + 900
    with browser_for(old_admin(), admin=True) as admin:
        while len(results) < len(accounts):
            for account in accounts:
                owner = account["coder_user_id"]
                namespace = "coder-u-" + owner
                pods = json.loads(kubeops.kube(["-n", namespace, "get", "pods", "-l",
                                               "lab.example/home-init=true", "-o", "json"]))
                for pod in pods["items"]:
                    key = (pod["metadata"]["uid"], pod["status"].get("phase"))
                    if key not in seen:
                        seen.add(key)
                        save("init-observed-" + account["username"] + "-" + key[0] + "-" + str(key[1]), pod)
                        print(account["username"] + " init " + str(key[1]), flush=True)
                home = admin.api("GET", "/api/v2/lab/platform/admin/users/" + owner + "/home")
                save(account["username"] + "-home-latest", home)
                if home.get("status") == "FAILED":
                    raise ValueError(account["username"] + " Home failed; preserve its task evidence")
                if home.get("status") != "READY" or owner in results:
                    continue
                claim = kubeops.get("pvc", "home-" + owner.replace("-", ""), namespace)
                pv = cluster("pv", claim["spec"]["volumeName"])
                volume = kubeops.get("volumes.longhorn.io", pv["spec"]["csi"]["volumeHandle"], "longhorn-system")
                desired, _ = runtime.call("GET", "/internal/v1/runtime/desired-state")
                user = next(u for u in desired["users"] if u["user_id"] == owner)
                if (not user["home"]["initialized"] or not home["quota"]["configured"]
                        or claim["status"]["phase"] != "Bound"
                        or pv["spec"]["claimRef"]["uid"] != claim["metadata"]["uid"]
                        or volume["spec"].get("backupTargetName") != "nas-main"):
                    raise ValueError("Home readiness is missing real initialization/CSI/NAS evidence")
                results[owner] = {"username": account["username"], "owner": owner, "home": home,
                                  "initialized": True, "claim_uid": claim["metadata"]["uid"],
                                  "volume": volume["metadata"]["name"], "backup_target_name": "nas-main"}
                print(account["username"] + " Home READY, initialized=true, nas-main", flush=True)
            if len(results) == len(accounts):
                break
            if time.monotonic() >= deadline:
                raise TimeoutError("Home not ready; retain tasks/leases/claims for inspection")
            time.sleep(3)
    preserve(plan)
    save("homes-ready", {"homes": list(results.values()), "old_claims_preserved": True})
    plan["state"] = "two_real_homes_ready_pending_workspace_checks"
    private_write(BUNDLE / "PLAN.json", plan)


if __name__ == "__main__":
    main()

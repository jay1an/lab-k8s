#!/usr/bin/env python3
"""Verify the real Portal summary using normal sessions; no workspace/storage writes."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy/coder-candidate/home-pilot-r22/operator"))
from common import BASE, BUNDLE, Browser, browser_for, kubeops, old_admin, private_write


def main():
    bundle = ROOT / "target/prepare-policy-r30k"
    original = ROOT / "target/prepare-storage-r30"
    targets = json.loads((original / "private/homes.json").read_text())["homes"]
    accounts = json.loads((BUNDLE / "private/accounts.json").read_text())["accounts"]
    admin_account = old_admin()
    accounts = [admin_account, *[a for a in accounts if a["username"] in ("r22a", "r22b")]]
    assert len(accounts) == 3
    public = Browser()
    public.api("GET", "/api/v2/lab/platform/me", expected=(401,))
    _, _, raw = public.request("GET", BASE + "/lab/build-metadata.json")
    metadata = json.loads(raw)
    assert metadata["source_ref"] == (original / "SOURCE_REF").read_text().strip()
    assert metadata["environment"] == "production" and metadata["fixture_allowed"] is False
    assert metadata["dirty"] is False
    comparisons = []
    with browser_for(admin_account, admin=True) as admin:
        for account in accounts:
            is_admin = account["coder_user_id"] == admin_account["coder_user_id"]
            with browser_for(account, admin=is_admin) as member:
                owner = account["coder_user_id"]
                target = next(t for t in targets if t["owner_id"] == owner)
                for _ in range(3):
                    summary = member.api("GET", "/api/v2/lab/platform/me")
                    home = summary["home"]
                    full = member.api("GET", "/api/v2/lab/platform/me/home")
                    managed = admin.api("GET", "/api/v2/lab/platform/admin/users/" + owner)["home"]
                    keys = ("coder_user_id", "status", "backend", "quota", "disk_usage", "storage_location")
                    if all(home.get(k) == full.get(k) == managed.get(k) for k in keys):
                        break
                else:
                    raise ValueError("summary/full/admin Home views did not converge: " + account["username"])
                assert summary["csrf_token"] and summary["subject"]["coder_user_id"] == owner
                assert home["status"] == "READY" and home["backend"]["volume_name"] == target["volume"]
                assert home["quota"]["hard_limit_bytes"] == target["hard_limit_bytes"]
                location = home["storage_location"]
                assert location["status"] == "fresh" and location["kind"] == target["backend_kind"]
                assert location["nodes"] and location["observed_at"]
                if target["backend_kind"] == "nfs":
                    quota = home["quota"]
                    assert type(quota["used_bytes"]) is int and quota["used_bytes"] >= 0
                    assert quota["usage_status"] == "fresh" and quota["usage_source"] == "project_quota"
                if not is_admin:
                    member.api("GET", "/api/v2/lab/platform/admin/users/" + owner, expected=(403,))
                comparisons.append({"username": account["username"], "home": home,
                                    "summary_full_admin_equal": True})
    before = json.loads((bundle / "evidence/protected-services-before.json").read_text())
    for old in before["deployments"]:
        current = kubeops.get("deployment", old["name"], old["namespace"])
        assert current["metadata"]["uid"] == old["uid"]
        assert current["spec"]["template"]["spec"] == old["pod_spec"]
    units = subprocess.check_output(["systemctl", "show", "lab-storage-observer-nfs.service",
        "lab-storage-observer-longhorn.service", "-p", "Id", "-p", "ActiveState", "-p", "SubState"], text=True)
    assert units == before["observer_units"]
    claims = json.loads(kubeops.kube(["get", "pvc", "-A", "-o", "json"]))["items"]
    plan = json.loads((bundle / "PLAN.json").read_text())
    assert len(claims) == len(plan["claims"])
    pods = json.loads(kubeops.kube(["get", "pods", "-A", "-o", "json"]))["items"]
    running = [p for p in pods if p["metadata"]["namespace"].startswith("coder-u-")
               and p["status"].get("phase") == "Running"]
    assert {p["metadata"]["uid"] for p in running} == {p["uid"] for p in plan["running_workspace_pods"]}
    result = {"verified": True, "summary_consumed_by_portal": True, "owners": comparisons,
              "protected_services_unchanged": True, "observers_active": True, "portal_metadata": metadata,
              "claims": len(claims), "running_workspaces": len(running), "workspace_actions": False}
    private_write(bundle / "evidence/portal-summary-live.json", result)
    print(json.dumps({k: result[k] for k in ("verified", "summary_consumed_by_portal", "claims",
                                           "running_workspaces", "protected_services_unchanged")}))


if __name__ == "__main__":
    main()

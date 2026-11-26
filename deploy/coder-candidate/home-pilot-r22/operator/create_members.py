#!/usr/bin/env python3
"""Create only the two approved OIDC pilot members; keep credentials private."""
import json
import os
import urllib.parse
from common import (ROOT, BUNDLE, Client, browser_for, old_admin, private_write,
                    save, secret, kubeops, trial_support)


def main():
    os.umask(0o077)
    plan = json.loads((BUNDLE / "PLAN.json").read_text())
    if not plan.get("authorization"):
        raise ValueError("the full pilot must be authorized first")
    path = BUNDLE / "private/accounts.json"
    records = json.loads(path.read_text()) if path.exists() else {"accounts": []}
    existing = {a["username"]: a for a in records["accounts"]}
    services = json.loads(kubeops.kube(["-n", "lab-idp-candidate", "get", "services", "-o", "json"]))["items"]
    svc = next(s for s in services if any(p.get("name") == "http" for p in s["spec"]["ports"]))
    port = next(p["port"] for p in svc["spec"]["ports"] if p.get("name") == "http")
    idp = Client("http://" + svc["spec"]["clusterIP"] + ":" + str(port))
    grant, _ = idp.call("POST", "/realms/master/protocol/openid-connect/token", form={
        "client_id": "admin-cli", "grant_type": "password",
        "username": secret("lab-idp-candidate", "lab-idp-admin", "username"),
        "password": secret("lab-idp-candidate", "lab-idp-admin", "password")})
    idp.headers = {"Authorization": "Bearer " + grant["access_token"]}
    del grant
    svc = kubeops.get("service", "coder", "lab-coder-official")
    coder = Client("http://" + svc["spec"]["clusterIP"] + ":3000")
    password = old_admin()["password"]
    with trial_support.maintenance(BUNDLE) as owner_token:
        orgs, _ = coder.call("GET", "/api/v2/users/me/organizations", token=owner_token)
        if len(orgs) != 1:
            raise ValueError("expected the one candidate organization")
        org = orgs[0]["id"]
        for alias, uid in [("A", 31011), ("B", 31012)]:
            name = plan["members"][alias]["username"]
            if name not in ("r22a", "r22b"):
                raise ValueError("unexpected new pilot account")
            record = existing.get(name)
            users, _ = idp.call("GET", "/admin/realms/lab-candidate/users?" + urllib.parse.urlencode({"username": name, "exact": "true"}))
            if users and (record is None or record.get("idp_user_id") != users[0]["id"]):
                raise ValueError("IdP name exists outside this pilot record")
            if not record:
                record = {"alias": alias, "username": name, "linux_username": name,
                          "uid": uid, "gid": uid, "email": name + "@users.coder.invalid",
                          "password": password, "is_admin": False}
                records["accounts"].append(record)
                existing[name] = record
            if not users:
                _, headers = idp.call("POST", "/admin/realms/lab-candidate/users", {
                    "username": name, "email": record["email"], "firstName": name, "lastName": "Pilot", "emailVerified": True, "enabled": True,
                    "credentials": [{"type": "password", "value": password, "temporary": False}]}, expected=(201,))
                record["idp_user_id"] = (headers.get("Location") or headers["location"]).rstrip("/").rsplit("/", 1)[1]
                private_write(path, records)
            profile, _ = idp.call("GET", "/admin/realms/lab-candidate/users/" + record["idp_user_id"])
            if not profile.get("firstName") or not profile.get("lastName"):
                profile.update(firstName=name, lastName="Pilot")
                idp.call("PUT", "/admin/realms/lab-candidate/users/" + record["idp_user_id"], profile, expected=(204,))
            current, _ = coder.call("GET", "/api/v2/users?limit=200", token=owner_token)
            hits = [u for u in current["users"] if u["username"] == name]
            if hits and record.get("coder_user_id") != hits[0]["id"]:
                raise ValueError("Coder name exists outside this pilot record")
            if hits:
                user = hits[0]
            else:
                user, _ = coder.call("POST", "/api/v2/users", {"email": record["email"], "username": name,
                    "name": name, "login_type": "oidc", "organization_ids": [org]}, token=owner_token, expected=(201,))
                record["coder_user_id"] = user["id"]
                records["organization_id"] = org
                private_write(path, records)
            roles = [r if isinstance(r, str) else r["name"] for r in user.get("roles", [])]
            if user["login_type"] != "oidc" or "owner" in roles:
                raise ValueError("new member has the wrong login type or role")
            print(name + " created as an OIDC member", flush=True)
    proof = []
    for record in records["accounts"]:
        with browser_for(record) as browser:
            proof.append({"username": record["username"], "coder_user_id": record["coder_user_id"],
                          "policy_same_uuid": browser.me["subject"]["coder_user_id"] == record["coder_user_id"],
                          "is_admin": browser.me["subject"]["is_admin"]})
    save("new-members-oidc", {"members": proof, "organization_id": records["organization_id"]})
    plan["new_coder_uuids"] = [a["coder_user_id"] for a in records["accounts"]]
    plan["state"] = "new_members_oidc_verified"
    private_write(BUNDLE / "PLAN.json", plan)
    print(json.dumps({"created_members": len(proof), "oidc_and_policy_verified": True}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        save("members-phase-failure", {"type": type(exc).__name__, "error": str(exc)})
        print("Member creation stopped: " + str(exc), flush=True)
        raise SystemExit(1) from None

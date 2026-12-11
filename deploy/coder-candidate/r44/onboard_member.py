#!/usr/bin/env python3
"""Idempotent single-member onboarding candidate. Tokens come from env/stdin; never log them."""
import json, os, sys, urllib.error, urllib.request

def env(name, required=True):
    v = os.environ.get(name, "")
    if required and not v:
        raise SystemExit(f"missing {name}")
    return v

def call(base, method, path, token, body=None, expected=(200, 201, 202, 204, 409)):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base.rstrip("/") + path, data=data, method=method,
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read()
        try: parsed = json.loads(raw) if raw else {}
        except ValueError: parsed = {}
        if e.code not in expected:
            raise SystemExit(f"{method} {path} -> HTTP {e.code} {parsed.get('code','')}")
        return e.code, parsed

def main():
    inp = json.load(open(sys.argv[1]))
    owner = inp["coder_user_id"]; user = inp["username"]
    uid, gid = int(inp["linux_uid"]), int(inp["linux_gid"])
    if uid < 10000 or gid < 10000: raise SystemExit("uid/gid must be >=10000")
    coder = env("CODER_URL"); policy = env("POLICY_URL")
    member = env("CODER_SESSION_TOKEN"); admin = env("POLICY_ADMIN_TOKEN"); storage = env("STORAGE_RUNTIME_TOKEN")
    _, cu = call(coder, "GET", "/api/v2/users/me", member, expected=(200,))
    _, pu = call(policy, "GET", "/api/v2/lab/platform/me", member, expected=(200,))
    if cu.get("id") != owner or pu.get("subject", {}).get("coder_user_id") != owner:
        raise SystemExit("Coder/Policy UUID does not match the approved owner")
    if pu.get("subject", {}).get("is_admin"): raise SystemExit("member unexpectedly has admin role")
    code, _ = call(policy, "PATCH", f"/api/v2/lab/platform/admin/users/{owner}", admin,
                   {"reason": "R44 single CPU member onboarding", "limits": inp["limits"]}, expected=(200,))
    code2, _ = call(policy, "POST", "/internal/v1/storage/home/identities", storage,
                    {"owner_id": owner, "uid": uid, "gid": gid, "linux_username": user}, expected=(201, 409))
    if code2 == 409: raise SystemExit("POSIX identity conflict: existing values differ")
    hcode, home = call(policy, "GET", f"/api/v2/lab/platform/admin/users/{owner}/home", admin, expected=(200, 404))
    if hcode == 404:
        hcode, home = call(policy, "POST", f"/api/v2/lab/platform/admin/users/{owner}/home", admin,
                           inp["home"], expected=(202, 409))
        if hcode == 409:
            _, home = call(policy, "GET", f"/api/v2/lab/platform/admin/users/{owner}/home", admin, expected=(200,))
    print(json.dumps({"owner_id": owner, "username": user, "limits_applied": code == 200,
                      "identity_registered": code2 in (200, 201), "home_status": home.get("status", ""),
                      "home_requested": hcode in (200, 202)}, sort_keys=True))

if __name__ == "__main__":
    main()

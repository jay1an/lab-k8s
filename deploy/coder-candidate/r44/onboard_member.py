#!/usr/bin/env python3
"""Idempotent single CPU member onboarding candidate. Tokens come from env; never log them."""
import json, os, sys, time, urllib.error, urllib.request

def env(name):
    v = os.environ.get(name, "")
    if not v: raise SystemExit(f"missing {name}")
    return v

def call(base, method, path, token, body=None, expected=(200, 201, 202, 204, 409), bearer=True):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    h["Authorization" if bearer else "Coder-Session-Token"] = ("Bearer " + token) if bearer else token
    req = urllib.request.Request(base.rstrip("/") + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read(); return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read()
        try: parsed = json.loads(raw) if raw else {}
        except ValueError: parsed = {}
        if e.code not in expected: raise SystemExit(f"{method} {path} -> HTTP {e.code} {parsed.get('code','')}")
        return e.code, parsed

def fail(stage, message):
    print(json.dumps({"stage": stage, "status": "stopped", "error": message}, sort_keys=True))
    raise SystemExit(1)

def main():
    inp = json.load(open(sys.argv[1]))
    owner = inp["coder_user_id"]; user = inp["username"]
    uid, gid = int(inp["linux_uid"]), int(inp["linux_gid"])
    if uid < 10000 or gid < 10000: fail("validate", "uid/gid must be >=10000")
    coder = env("CODER_URL"); policy = env("POLICY_URL"); runtime = env("RUNTIME_URL")
    member = env("CODER_SESSION_TOKEN"); admin = env("POLICY_ADMIN_TOKEN")
    storage = env("STORAGE_RUNTIME_TOKEN"); runtime_token = env("RUNTIME_TOKEN")
    _, cu = call(coder, "GET", "/api/v2/users/me", member, bearer=False, expected=(200,))
    _, pu = call(policy, "GET", "/api/v2/lab/platform/me", member, bearer=False, expected=(200,))
    if cu.get("id") != owner or pu.get("subject", {}).get("coder_user_id") != owner:
        fail("identity", "Coder/Policy UUID does not match the approved owner")
    if pu.get("subject", {}).get("is_admin"): fail("identity", "member unexpectedly has admin role")
    call(policy, "PATCH", f"/api/v2/lab/platform/admin/users/{owner}", admin,
         {"reason": "R44 single CPU member onboarding", "limits": inp["limits"]}, bearer=False)
    code, _ = call(policy, "POST", "/internal/v1/storage/home/identities", storage,
                   {"owner_id": owner, "uid": uid, "gid": gid, "linux_username": user}, expected=(201, 409))
    if code == 409: fail("identity", "POSIX identity conflict: existing values differ")
    # W3 namespace readiness gate: no Home request before the managed namespace exists.
    deadline = time.time() + 60
    while True:
        _, ds = call(runtime, "GET", "/internal/v1/runtime/desired-state", runtime_token, expected=(200,))
        ready = any(u.get("user_id") == owner and u.get("namespace_ready") for u in ds.get("users", []))
        if ready: break
        if time.time() > deadline: fail("namespace", "namespace_ready is false for the approved owner")
        time.sleep(2)
    hcode, home = call(policy, "GET", f"/api/v2/lab/platform/admin/users/{owner}/home", admin, bearer=False, expected=(200, 404))
    status = home.get("status", "")
    if hcode == 404 or status in ("", "NOT_CONFIGURED"):
        hcode, home = call(policy, "POST", f"/api/v2/lab/platform/admin/users/{owner}/home", admin,
                           inp["home"], bearer=False, expected=(202, 409))
        if hcode == 409:
            _, home = call(policy, "GET", f"/api/v2/lab/platform/admin/users/{owner}/home", admin, bearer=False, expected=(200,))
            status = home.get("status", "")
    # QUEUED/PENDING/PROVISIONING is not ready; FAILED stops; READY requires backend evidence.
    deadline = time.time() + 900
    while status not in ("READY", "FAILED"):
        if time.time() > deadline: fail("home", f"home still {status or 'UNKNOWN'} after timeout")
        time.sleep(5)
        _, home = call(policy, "GET", f"/api/v2/lab/platform/admin/users/{owner}/home", admin, bearer=False, expected=(200,))
        status = home.get("status", "")
    if status == "FAILED": fail("home", "home provisioning FAILED")
    backend = home.get("backend") or {}
    if not backend.get("volume_name"): fail("home", "home READY without backend volume evidence")
    print(json.dumps({"owner_id": owner, "username": user, "stage": "ready",
                      "limits_applied": True, "identity_registered": True,
                      "namespace_ready": True, "home_status": status,
                      "home_volume": backend.get("volume_name")}, sort_keys=True))

if __name__ == "__main__":
    main()

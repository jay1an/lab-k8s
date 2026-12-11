#!/usr/bin/env python3
"""Idempotent single CPU member onboarding candidate. Tokens come from env; never log them."""
import json, os, sys, time, urllib.error, urllib.request

ALLOWED = {"cpu_millicores", "memory_bytes", "gpu_standard", "gpu_premium", "max_workspaces", "scratch_bytes", "home_bytes"}

def env(name):
    v = os.environ.get(name, "")
    if not v: raise SystemExit(f"missing {name}")
    return v

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise SystemExit("redirect refused: service endpoints must not redirect")

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)

def call(base, method, path, token, body=None, expected=(200, 201, 202, 204, 409), bearer=True):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    h["Authorization" if bearer else "Coder-Session-Token"] = ("Bearer " + token) if bearer else token
    req = urllib.request.Request(base.rstrip("/") + path, data=data, method=method, headers=h)
    try:
        with OPENER.open(req, timeout=20) as r:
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

def validate_limits(limits):
    if not isinstance(limits, dict) or not limits: fail("validate", "limits are required")
    unknown = set(limits) - ALLOWED
    if unknown: fail("validate", "unknown limit fields: " + ",".join(sorted(unknown)))
    for k in ("gpu_standard", "gpu_premium", "scratch_bytes"):
        if type(limits.get(k)) is not int or limits[k] != 0:
            fail("validate", f"first CPU member requires an explicit {k}=0")
    if int(limits.get("cpu_millicores", 0)) <= 0 or int(limits.get("memory_bytes", 0)) <= 0:
        fail("validate", "CPU and memory limits are required")
    if int(limits.get("home_bytes", 0)) <= 0: fail("validate", "home_bytes is required")

def check_limits(got, want):
    for k, v in want.items():
        if int(got.get(k, -1)) != int(v): fail("limits", f"readback mismatch for {k}")

def main():
    with open(sys.argv[1], encoding="utf-8") as handle:
        inp = json.load(handle)
    owner = inp["coder_user_id"]; user = inp["username"]
    uid, gid = int(inp["linux_uid"]), int(inp["linux_gid"])
    if uid < 10000 or gid < 10000: fail("validate", "uid/gid must be >=10000")
    validate_limits(inp["limits"])
    coder = env("CODER_URL"); policy = env("POLICY_URL"); internal = env("POLICY_INTERNAL_URL"); runtime = env("RUNTIME_URL")
    member = env("CODER_SESSION_TOKEN"); admin = env("POLICY_ADMIN_TOKEN")
    storage = env("STORAGE_RUNTIME_TOKEN"); runtime_token = env("RUNTIME_TOKEN")
    _, cu = call(coder, "GET", "/api/v2/users/me", member, bearer=False, expected=(200,))
    _, pu = call(policy, "GET", "/api/v2/lab/platform/me", member, bearer=False, expected=(200,))
    if cu.get("id") != owner or pu.get("subject", {}).get("coder_user_id") != owner:
        fail("identity", "Coder/Policy UUID does not match the approved owner")
    if pu.get("subject", {}).get("is_admin"): fail("identity", "member unexpectedly has admin role")
    code, _ = call(policy, "PATCH", f"/api/v2/lab/platform/admin/users/{owner}", admin,
                   {"reason": "R44 single CPU member onboarding", "limits": inp["limits"]}, bearer=False, expected=(200,))
    if code != 200: fail("limits", "quota PATCH did not return 200")
    _, detail = call(policy, "GET", f"/api/v2/lab/platform/admin/users/{owner}", admin, bearer=False, expected=(200,))
    if detail.get("subject", {}).get("coder_user_id") != owner: fail("limits", "readback UUID mismatch")
    check_limits(detail.get("limits", {}), inp["limits"])
    code, _ = call(internal, "POST", "/internal/v1/storage/home/identities", storage,
                   {"owner_id": owner, "uid": uid, "gid": gid, "linux_username": user}, expected=(201, 409))
    if code == 409: fail("identity", "POSIX identity conflict: existing values differ")
    deadline = time.time() + float(os.environ.get("NAMESPACE_WAIT_SECONDS", "60"))
    while True:
        _, ds = call(runtime, "GET", "/internal/v1/runtime/desired-state", runtime_token, expected=(200,))
        ns = "coder-u-" + owner
        match = [u for u in ds.get("users", []) if u.get("user_id") == owner]
        if match and match[0].get("namespace") == ns and match[0].get("owner_label") == owner and match[0].get("namespace_ready"):
            break
        if time.time() > deadline: fail("namespace", "namespace_ready/name/label is not ready for the approved owner")
        time.sleep(2)
    hcode, home = call(policy, "GET", f"/api/v2/lab/platform/admin/users/{owner}/home", admin, bearer=False, expected=(200, 404))
    status = home.get("status", "")
    if hcode == 404 or status in ("", "NOT_CONFIGURED"):
        hcode, home = call(policy, "POST", f"/api/v2/lab/platform/admin/users/{owner}/home", admin,
                           inp["home"], bearer=False, expected=(202, 409))
        if hcode == 409:
            _, home = call(policy, "GET", f"/api/v2/lab/platform/admin/users/{owner}/home", admin, bearer=False, expected=(200,))
            status = home.get("status", "")
    deadline = time.time() + float(os.environ.get("HOME_WAIT_SECONDS", "900"))
    while status not in ("READY", "FAILED"):
        if time.time() > deadline: fail("home", f"home still {status or 'UNKNOWN'} after timeout")
        time.sleep(5)
        _, home = call(policy, "GET", f"/api/v2/lab/platform/admin/users/{owner}/home", admin, bearer=False, expected=(200,))
        status = home.get("status", "")
    if status == "FAILED": fail("home", "home provisioning FAILED")
    if home.get("coder_user_id") != owner: fail("home", "home owner mismatch")
    backend = home.get("backend") or {}
    expected_claim = "home-" + owner.replace("-", "")
    if backend.get("kind") != "longhorn" or backend.get("claim") != expected_claim or not backend.get("volume_name"):
        fail("home", "READY home lacks longhorn/claim/volume evidence")
    print(json.dumps({"owner_id": owner, "username": user, "stage": "api_ready_pending_pvc",
                      "namespace": "coder-u-" + owner, "home_status": status,
                      "home_volume": backend.get("volume_name"), "claim": expected_claim,
                      "pvc_verification": "operator"}, sort_keys=True))

if __name__ == "__main__":
    main()

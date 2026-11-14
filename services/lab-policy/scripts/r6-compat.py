#!/usr/bin/env python3
"""Fixed official Coder v2.38.7 compatibility checks on a loopback instance.

Starts the unmodified official `coder server` against an isolated PostgreSQL
database, then probes the account, password and session behaviours the Lab
platform depends on. No cluster object is created and no live database is used.

Environment:
  CODER_BIN   path to the official coder binary (required)
  PG_DSN_BASE postgres://user@host:port/postgres (defaults to the test cluster)
  PORT        loopback port for coderd (default 18801)
"""
import json
import os
import random
import string
import subprocess
import sys
import time
import urllib.error
import urllib.request
import http.cookiejar
import base64
import hashlib
from pathlib import Path

CODER = os.environ["CODER_BIN"]
BASE_DSN = os.environ.get("PG_DSN_BASE", "postgres://labpolicy@127.0.0.1:55432/postgres?sslmode=disable")
PORT = int(os.environ.get("PORT", "18801"))
OUT = Path(__file__).resolve().parents[1] / "target" / "r6-compat"
URL = f"http://127.0.0.1:{PORT}"


def psql(sql, db="postgres"):
    host = BASE_DSN.split("@")[1].split("/")[0]
    user = BASE_DSN.split("://")[1].split("@")[0].split(":")[0]
    h, p = host.split(":")
    return subprocess.run(["psql", "-h", h, "-p", p, "-U", user, "-d", db, "-tAc", sql],
                          capture_output=True, text=True, check=True).stdout


# The environment may carry an HTTP proxy that breaks loopback requests.
_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, body=None, token=None, opener=None, csrf=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(URL + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Coder-Session-Token", token)
    if csrf:
        # Official Coder requires this for cookie-authenticated writes.
        req.add_header("X-CSRF-TOKEN", csrf)
        req.add_header("Origin", URL)
    try:
        resp = (opener or _NO_PROXY).open(req, timeout=10)
        return resp.status, dict(resp.headers), resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()


def wait_ready():
    for _ in range(480):
        try:
            if call("GET", "/api/v2/buildinfo")[0] == 200:
                return
        except Exception:
            pass
        time.sleep(0.25)
    raise SystemExit("coderd did not become ready")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    db = "coder_r6_" + "".join(random.choice(string.ascii_lowercase) for _ in range(6))
    psql(f"CREATE DATABASE {db}")
    log = open(OUT / "coderd.log", "w")
    env = dict(os.environ)
    proc = subprocess.Popen([CODER, "server",
                             "--postgres-url", BASE_DSN.replace("/postgres?", f"/{db}?"),
                             "--http-address", f"127.0.0.1:{PORT}",
                             "--access-url", URL,
                             "--provisioner-daemons", "0",
                             "--telemetry=false"],
                            stdout=log, stderr=subprocess.STDOUT, env=env)
    results = []
    try:
        wait_ready()
        def redact(value):
            if isinstance(value, dict):
                return {k: ("<redacted>" if k in ("session_token", "key") else redact(v))
                        for k, v in value.items()}
            if isinstance(value, list):
                return [redact(v) for v in value]
            return value

        failures = []

        def record(name, status, body, note=""):
            try:
                parsed = json.loads(body)
            except Exception:
                parsed = body[:200]
            results.append({"case": name, "status": status, "response": redact(parsed), "note": note})
            if status >= 500:
                failures.append((name, status))

        synthetic = "alice@users.coder.invalid"
        # 1. no email at all
        st, _, body = call("POST", "/api/v2/users/first",
                           {"email": "", "username": "alice", "password": "ValidPassw0rd!", "name": "Alice"})
        record("first_user_without_email", st, body)
        # 2. five-character password
        st, _, body = call("POST", "/api/v2/users/first",
                           {"email": synthetic, "username": "alice", "password": "12345", "name": "Alice"})
        record("first_user_five_char_password", st, body)
        st, _, body = call("POST", "/api/v2/users/first",
                           {"email": "bob@users.coder.invalid", "username": "bob", "password": "Ab3!x", "name": "Bob"})
        record("first_user_five_char_complex_password", st, body)
        st, _, body = call("POST", "/api/v2/users/first",
                           {"email": "carol@users.coder.invalid", "username": "carol", "password": "12345678", "name": "Carol"})
        record("first_user_eight_digit_password", st, body)
        # 3. valid creation with a synthetic reserved-domain email
        st, _, body = call("POST", "/api/v2/users/first",
                           {"email": synthetic, "username": "alice", "password": "ValidPassw0rd!", "name": "Alice"})
        record("first_user_synthetic_email", st, body)
        user_id = None
        org_id = None
        if st == 201:
            parsed = json.loads(body)
            user_id = parsed.get("user_id") or parsed.get("id") or (parsed.get("user") or {}).get("id")
            org_id = parsed.get("organization_id")

        # 4. username as the login identifier (official login is email based)
        st, _, body = call("POST", "/api/v2/users/login", {"email": "alice", "password": "ValidPassw0rd!"})
        record("login_with_username_only", st, body)
        # 5. synthetic email login
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(jar))
        st, headers, body = call("POST", "/api/v2/users/login", {"email": synthetic, "password": "ValidPassw0rd!"}, opener=opener)
        record("login_with_synthetic_email", st, body)
        session = json.loads(body).get("session_token") if st == 200 else None
        cookies = [c.name for c in jar]
        csrf = next((c.value for c in jar if c.name == "csrf_token"), None)
        # 6. cookie works on /users/me
        st, _, body = call("GET", "/api/v2/users/me", opener=opener)
        record("session_cookie_me", st, body, "cookie=" + ",".join(cookies))
        # 7. bogus cookie
        st, _, body = call("GET", "/api/v2/users/me", token="not-a-session")
        record("invalid_session_me", st, body)
        # 8. service account + token, read workspaces
        st, _, body = call("POST", "/api/v2/users", {"username": "lab-svc", "service_account": True},
                           opener=opener, csrf=csrf)
        record("create_service_account", st, body)
        svc_id = None
        if st == 201:
            parsed = json.loads(body)
            svc_id = parsed.get("user_id") or parsed.get("id") or (parsed.get("user") or {}).get("id")
        token = None
        if svc_id:
            st, _, body = call("POST", f"/api/v2/users/{svc_id}/keys/tokens",
                               {"name": "r6-read", "lifetime": 86400}, opener=opener, csrf=csrf)
            record("create_service_token", st, body)
            token = json.loads(body).get("key") if st == 201 else None
        if token:
            st, _, body = call("GET", "/api/v2/workspaces", token=token)
            record("service_account_read_workspaces", st, body, "service account read only")

        # 9. a second member with a valid password, for admin operations
        bob_id = None
        bob_jar = http.cookiejar.CookieJar()
        bob = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                          urllib.request.HTTPCookieProcessor(bob_jar))
        st, _, body = call("POST", "/api/v2/users", {"username": "bob", "email": "bob@users.coder.invalid",
                                                     "password": "ValidPassw0rd!", "organization_ids": [org_id]},
                           opener=opener, csrf=csrf)
        record("create_member_with_email", st, body)
        if st == 201:
            parsed = json.loads(body)
            bob_id = parsed.get("user_id") or parsed.get("id")
        st, _, body = call("POST", "/api/v2/users/login",
                           {"email": "bob@users.coder.invalid", "password": "ValidPassw0rd!"}, opener=bob)
        record("member_login", st, body)

        # 10. admin reset to a five-character password
        if bob_id:
            st, _, body = call("PUT", f"/api/v2/users/{bob_id}/password",
                               {"old_password": "", "password": "Ab3!x"}, opener=opener, csrf=csrf)
            record("admin_reset_five_char_password", st, body)
            st, _, body = call("PUT", f"/api/v2/users/{bob_id}/password",
                               {"old_password": "", "password": "ValidPassw0rd2!"}, opener=opener, csrf=csrf)
            record("admin_reset_valid_password", st, body)

        # 11. an existing five-character hash still authenticates: official
        # policy is enforced on creation/reset, not on verification.
        if bob_id:
            # Official Coder uses PBKDF2-SHA256, not bcrypt.
            salt = os.urandom(16)
            digest = hashlib.pbkdf2_hmac("sha256", b"Ab3!x", salt, 65535, 64)
            h = "$pbkdf2-sha256$65535$" + base64.b64encode(salt).decode().rstrip("=") + "$" + \
                base64.b64encode(digest).decode().rstrip("=")
            psql("UPDATE users SET hashed_password=decode('" + h.encode().hex() + "','hex') WHERE id='" + bob_id + "'", db=db)
            st, _, body = call("POST", "/api/v2/users/login",
                               {"email": "bob@users.coder.invalid", "password": "Ab3!x"})
            record("existing_five_char_password_login", st, body)

        # 12. stable immutable id
        if user_id:
            st, _, body = call("GET", f"/api/v2/users/{user_id}", opener=opener)
            record("user_id_stable", st, body, f"created={user_id}")

        # 13. suspend another account and confirm its session stops working
        if bob_id:
            st, _, body = call("PUT", f"/api/v2/users/{bob_id}/status/suspend", body={}, opener=opener, csrf=csrf)
            record("suspend_member", st, body)
            st, _, body = call("GET", "/api/v2/users/me", opener=bob)
            record("suspended_member_session_me", st, body)

        expect = {
            "first_user_without_email": 400,
            "first_user_five_char_password": 400,
            "first_user_synthetic_email": 201,
            "login_with_username_only": 400,
            "login_with_synthetic_email": 201,
            "session_cookie_me": 200,
            "invalid_session_me": 401,
            "create_service_account": 403,
            "admin_reset_five_char_password": 400,
            "admin_reset_valid_password": 204,
            "existing_five_char_password_login": 201,
            "suspend_member": 200,
            "suspended_member_session_me": 401,
        }
        for name, want in expect.items():
            row = next((r for r in results if r["case"] == name), None)
            if row is None or row["status"] != want:
                failures.append((name, row["status"] if row else None, want))
        # The login endpoint answers 201; a 200-only check would silently skip.
        login = next((r for r in results if r["case"] == "login_with_synthetic_email"), None)
        if login is None or login["status"] != 201:
            failures.append(("login_status_must_be_201", login))
        (OUT / "results.json").write_text(json.dumps(results, indent=2))
        print(json.dumps(results, indent=2))
        if failures:
            print("compat failures:", failures, file=sys.stderr)
            return 1
        return 0
    finally:
        proc.send_signal(subprocess.signal.SIGTERM)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        try:
            psql(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
        except Exception as e:
            print("cleanup failed", e, file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())

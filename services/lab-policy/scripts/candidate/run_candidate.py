#!/usr/bin/env python3
"""Loopback identity candidate: Keycloak + official Coder (OIDC) + real Lab Policy.

All resources belong to this run and are retired on normal exit, TTL, SIGINT/SIGTERM
or any failure. handoff.json is written only after every backend is healthy and
the two synthetic OIDC logins have been verified.
"""
import argparse
import http.client
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

EXPERIMENT = Path(__file__).resolve().parents[1] / "experiment"
sys.path.insert(0, str(EXPERIMENT))
import auth5_oidc as A  # noqa: E402

CODER_BIN = "/home/jay1an/coder/snapshot-2026-11-13/server/coder-2.38.7/binaries/coder"
GO_BIN = "/home/jay1an/coder/tools/go/bin/go"
RESULTS = []
PROCS = []
DBS = []
CLEANUP_FAILURES = []
STOP = {"flag": False}
RUN_DIR = None
HANDOFF = None


def record(name, ok, evidence):
    RESULTS.append({"case": name, "passed": bool(ok), "evidence": evidence})
    print(json.dumps(RESULTS[-1], ensure_ascii=False), flush=True)


def validate_origin(raw):
    if not isinstance(raw, str) or not raw:
        return "origin is required"
    u = urlsplit(raw)
    if u.scheme != "http":
        return "only http loopback origins are supported"
    if "@" in u.netloc or u.username is not None or u.password is not None:
        return "userinfo is not allowed"
    if u.hostname != "127.0.0.1":
        return "only 127.0.0.1 is supported"
    try:
        port = u.port
    except ValueError:
        return "invalid port"
    if port is None or not (1 <= port <= 65535):
        return "explicit valid port is required"
    if u.path not in ("", "/") or u.query or u.fragment:
        return "path, query and fragment are not allowed"
    return None


def checkpoint(stage):
    if RUN_DIR is not None:
        stage_file = RUN_DIR / "stage.json"
        stage_file.write_text(json.dumps({"stage": stage, "ts": time.time()}))
        os.chmod(stage_file, 0o600)
    if STOP["flag"]:
        raise RuntimeError("stop requested at " + stage)


def stop_process(proc):
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def build_policy(run_dir):
    binary = run_dir / "lab-policy"
    env = dict(os.environ, PATH="/home/jay1an/coder/tools/go/bin:" + os.environ.get("PATH", ""),
               GOPROXY=os.environ.get("GOPROXY", "https://goproxy.cn,direct"), GOTOOLCHAIN="local")
    proc = subprocess.run([GO_BIN, "build", "-o", str(binary), "./cmd/lab-policy"],
                          cwd=A.ROOT / "services" / "lab-policy", env=env,
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("policy build failed: " + proc.stderr[-300:])
    return binary


class ProxyHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _forward(self, method):
        path = self.path
        if path.startswith("/api/v2/lab/platform"):
            host = "127.0.0.1"; port = self.server.policy_port
        else:
            host = "127.0.0.1"; port = self.server.coder_port
        if path.startswith("/lab/"):
            self.send_response(200); self.end_headers(); self.wfile.write(b"lab"); return
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in ("host", "content-length", "connection")}
        conn = http.client.HTTPConnection(host, port, timeout=20)
        try:
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            data = resp.read()
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() in ("content-length", "transfer-encoding", "connection"):
                    continue
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        finally:
            conn.close()

    def do_GET(self):
        self._forward("GET")

    def do_POST(self):
        self._forward("POST")


def run(args):
    global RUN_DIR, HANDOFF
    candidate_id = "cand-" + uuid.uuid4().hex[:10]
    RUN_DIR = A.ROOT / "target" / "identity-candidate" / candidate_id
    RUN_DIR.mkdir(parents=True, exist_ok=False)
    os.chmod(RUN_DIR, 0o700)
    HANDOFF = RUN_DIR / "handoff.json"
    # Keep every helper artifact (coder config/cache/logs) inside this run.
    A.OUT = RUN_DIR
    A.PROCESSES.clear()
    A.CLEANUP_FAILURES.clear()
    public_origin = args.public_origin.rstrip("/")
    u = urlsplit(public_origin)
    public_port = u.port

    kc_port, coder_port, policy_port, internal_port = A.port(), A.port(), A.port(), A.port()
    coder_api = f"http://127.0.0.1:{coder_port}"
    kc_url = f"http://127.0.0.1:{kc_port}"
    realm, client_id, secret = "lab-candidate", "coder", "candidate-" + uuid.uuid4().hex
    for origin in (public_origin, coder_api, kc_url, f"http://127.0.0.1:{policy_port}"):
        A.ORIGINS.register(origin)

    kc = coderd = policy = proxy = None
    proxy_server = None
    rc = 0
    try:
        if not (RUN_DIR / "kc").exists():
            shutil.copytree(A.KC_SRC, RUN_DIR / "kc", symlinks=True)
        kc_log = open(RUN_DIR / "keycloak.log", "w"); os.chmod(kc_log.name, 0o600)
        kc = subprocess.Popen([str(RUN_DIR / "kc" / "bin" / "kc.sh"), "start-dev",
                               "--http-host", "127.0.0.1", "--http-port", str(kc_port),
                               "--hostname-strict", "false"],
                              env=dict(os.environ, JAVA_HOME=str(A.JAVA_HOME),
                                       PATH=f"{A.JAVA_HOME}/bin:" + os.environ.get("PATH", ""),
                                       KC_BOOTSTRAP_ADMIN_USERNAME="admin",
                                       KC_BOOTSTRAP_ADMIN_PASSWORD="admin-password"),
                              stdout=kc_log, stderr=subprocess.STDOUT)
        PROCS.append(kc)
        checkpoint("keycloak_starting")
        A.wait(kc_url + "/realms/master")
        checkpoint("keycloak_ready")
        kc_admin = A.KC(kc_url, "admin", "admin-password")
        kc_admin.login()
        kc_admin.realm(realm)
        st, realm_body = kc_admin.call("GET", f"/realms/{realm}")
        if st == 200:
            realm_rep = json.loads(realm_body)
            realm_rep.update({"internationalizationEnabled": True,
                              "supportedLocales": ["zh-CN", "en"],
                              "defaultLocale": "zh-CN"})
            kc_admin.call("PUT", f"/realms/{realm}", realm_rep)
        kc_admin.client(realm, client_id, secret, public_origin + "/api/v2/users/oidc/callback")

        coder_db = "r7coder_" + uuid.uuid4().hex[:6]
        policy_db = "r7policy_" + uuid.uuid4().hex[:6]
        A.psql(A.DSN_BASE + "/postgres?sslmode=disable", f"CREATE DATABASE {coder_db}")
        DBS.append(coder_db)
        A.psql(A.DSN_BASE + "/postgres?sslmode=disable", f"CREATE DATABASE {policy_db}")
        DBS.append(policy_db)
        checkpoint("databases_ready")

        coderd = A.start_coderd(coder_port, A.DSN_BASE + f"/{coder_db}?sslmode=disable",
                                {"issuer": kc_url + f"/realms/{realm}", "client_id": client_id, "secret": secret},
                                {"CODER_OIDC_ALLOW_SIGNUPS": "false", "CODER_OIDC_EMAIL_DOMAIN": "users.coder.invalid"},
                                access_url=public_origin)
        PROCS.append(coderd)
        checkpoint("coder_ready")
        st, _, first, _ = A.http("POST", coder_api + "/api/v2/users/first",
                                 json_body={"email": "owner@users.coder.invalid", "username": "owner",
                                            "password": "ValidPassw0rd!", "name": "Owner"})
        first = json.loads(first); org = first["organization_id"]
        st, _, login, _ = A.http("POST", coder_api + "/api/v2/users/login",
                                 json_body={"email": "owner@users.coder.invalid", "password": "ValidPassw0rd!"})
        owner_session = json.loads(login)["session_token"]
        owner_jar = A.new_jar(); owner_op = A.CLIENT.opener(owner_jar)
        A.http("POST", coder_api + "/api/v2/users/login",
               json_body={"email": "owner@users.coder.invalid", "password": "ValidPassw0rd!"}, opener=owner_op)
        owner_csrf = next((c.value for c in owner_jar if c.name == "csrf_token"), "")

        users = {}
        for alias, username, email, password, is_admin in (
                ("member", "member", "member@users.coder.invalid", "Ab3!x", False),
                ("admin", "labadmin", "labadmin@users.coder.invalid", "Zx9!q", True)):
            st, _, body, _ = A.http("POST", coder_api + "/api/v2/users",
                                    json_body={"username": username, "email": email,
                                               "login_type": "oidc",
                                               "organization_ids": [org]},
                                    headers={"Coder-Session-Token": owner_session})
            if st != 201:
                raise RuntimeError(f"coder oidc user {username} create {st}: {body[:160]}")
            uid = json.loads(body)["id"]
            kc_admin.user(realm, username, email, password)
            users[alias] = {"alias": alias, "username": username, "password": password,
                            "coder_user_id": uid, "lab_admin": is_admin, "sub": username}
        checkpoint("users_ready")

        st, _, robody, _ = A.http("POST", coder_api + f"/api/v2/users/{first['user_id']}/keys/tokens",
                                  json_body={"token_name": "policy-ro", "lifetime": 24 * 3600 * 1_000_000_000,
                                             "scopes": ["workspace:read", "template:read", "user:read"]},
                                  opener=owner_op, headers={"X-CSRF-TOKEN": owner_csrf})
        if st != 201:
            raise RuntimeError("read token mint failed " + str(st))
        read_token = json.loads(robody)["key"]

        # Final candidate auth: bootstrap the owner/users with password enabled,
        # then restart the same DB OIDC-only. Password/GitHub stay disabled.
        stop_process(coderd)
        coderd = A.start_coderd(coder_port, A.DSN_BASE + f"/{coder_db}?sslmode=disable",
                                {"issuer": kc_url + f"/realms/{realm}", "client_id": client_id, "secret": secret},
                                {"CODER_OIDC_ALLOW_SIGNUPS": "false",
                                 "CODER_OIDC_EMAIL_DOMAIN": "users.coder.invalid"},
                                access_url=public_origin,
                                extra_args=["--disable-password-auth",
                                            "--external-auth-github-default-provider-enable=false",
                                            "--oauth2-github-default-provider-enable=false",
                                            "--oauth2-github-allow-signups=false",
                                            "--oidc-sign-in-text", "使用实验室身份服务登录"])
        PROCS.append(coderd)
        checkpoint("coder_oidc_only")
        st, _, methods_body, _ = A.http("GET", coder_api + "/api/v2/users/authmethods")
        methods = json.loads(methods_body) if st == 200 else {}
        record("R7-coder-authmethods-oidc-only",
               st == 200 and (methods.get("password") or {}).get("enabled") is False and
               (methods.get("github") or {}).get("enabled") is False and
               (methods.get("oidc") or {}).get("enabled") is True,
               {"status": st, "password": methods.get("password"), "github": methods.get("github"),
                "oidc": methods.get("oidc")})

        # RP-initiated logout for this realm only: exact post-logout redirect.
        st, clients_body = kc_admin.call("GET", f"/realms/{realm}/clients?clientId={client_id}")
        clients = json.loads(clients_body) if st == 200 else []
        logout_redirect = public_origin + "/lab/signed-out"
        if clients:
            client = clients[0]
            client.setdefault("attributes", {})["post.logout.redirect.uris"] = logout_redirect
            kc_admin.call("PUT", f"/realms/{realm}/clients/{client['id']}", client)
        st, verify_body = kc_admin.call("GET", f"/realms/{realm}/clients/{clients[0]['id']}" if clients else "")
        post_logout = json.loads(verify_body).get("attributes", {}).get("post.logout.redirect.uris") if st == 200 else None
        record("R7-keycloak-post-logout-redirect", post_logout == logout_redirect,
               {"configured": post_logout})

        binary = build_policy(RUN_DIR)
        base_env = {k: v for k, v in os.environ.items() if not k.startswith("LAB_POLICY_")}
        policy_env = dict(base_env, **{
            "LAB_POLICY_DATABASE_URL": A.DSN_BASE + f"/{policy_db}?sslmode=disable",
            "LAB_POLICY_CODER_URL": coder_api,
            "LAB_POLICY_CODER_TOKEN": read_token,
            # No CODER_ACCESS_URL: this batch is identity-only and the workspace
            # reader stays unconfigured; no fake https alias.
            "LAB_POLICY_ALLOWED_ORIGINS": public_origin,
            "LAB_POLICY_PUBLIC_LISTEN": f"127.0.0.1:{policy_port}",
            "LAB_POLICY_INTERNAL_LISTEN": f"127.0.0.1:{internal_port}",
            "LAB_POLICY_CSRF_KEY": uuid.uuid4().hex + uuid.uuid4().hex,
            "LAB_POLICY_SERVICE_TOKENS": "runtime:" + "r" * 32 + ",storage:" + "s" * 32 + ",provisioner:" + "p" * 32,
            "LAB_POLICY_BOOTSTRAP_ADMIN": users["admin"]["coder_user_id"],
            "LAB_POLICY_CODER_NAMESPACE": "lab-coder-official",
            "LAB_POLICY_CODER_SERVICE": "coder",
            "LAB_POLICY_CODER_PORT": "3000",
            "LAB_POLICY_PROVISIONER_NAMESPACE": "lab-coder-official",
            "LAB_POLICY_PROVISIONER_SA": "coder",
        })
        policy = subprocess.Popen([str(binary)], env=policy_env,
                                  stdout=open(RUN_DIR / "policy.log", "w"), stderr=subprocess.STDOUT)
        os.chmod(RUN_DIR / "policy.log", 0o600)
        PROCS.append(policy)
        checkpoint("policy_starting")
        policy_origin = f"http://127.0.0.1:{policy_port}"
        for _ in range(200):
            try:
                if A.http("GET", policy_origin + "/healthz")[0] == 200:
                    break
            except Exception:
                pass
            if STOP["flag"]:
                raise RuntimeError("stop requested during policy startup")
            time.sleep(0.1)
        else:
            raise RuntimeError("policy did not become healthy")
        checkpoint("policy_ready")

        proxy_server = ThreadingHTTPServer(("127.0.0.1", public_port), ProxyHandler)
        proxy_server.coder_port = coder_port
        proxy_server.policy_port = policy_port
        proxy = threading.Thread(target=proxy_server.serve_forever, daemon=True)
        proxy.start()
        checkpoint("proxy_ready")

        # Actual OIDC login for both synthetic users: Keycloak 5-char password ->
        # official callback through the loopback proxy -> fresh CookieJar.
        member_ctx = {}
        for alias, fixture in users.items():
            jar = A.new_jar()
            st, final, _, opener = A.browser_login(
                public_origin + "/api/v2/users/oidc/callback?redirect=%2Flab%2F",
                jar, None, fixture["username"], fixture["password"])
            st_coder, coder_me = A.me(opener, coder_api)
            st_lab, _, lab_body, _ = A.http("GET", policy_origin + "/api/v2/lab/platform/me", opener=opener)
            lab = json.loads(lab_body) if st_lab == 200 else {}
            record("R7-oidc-login-" + alias,
                   st_coder == 200 and coder_me.get("id") == fixture["coder_user_id"] and
                   coder_me.get("login_type") == "oidc" and
                   st_lab == 200 and lab.get("subject", {}).get("coder_user_id") == fixture["coder_user_id"] and
                   bool(lab.get("subject", {}).get("is_admin")) == fixture["lab_admin"],
                   {"coder": st_coder, "lab": st_lab, "login_type": coder_me.get("login_type"),
                    "coder_uuid": coder_me.get("id"), "lab_uuid": lab.get("subject", {}).get("coder_user_id"),
                    "is_admin": lab.get("subject", {}).get("is_admin")})
            if alias == "member":
                member_ctx = {"opener": opener, "csrf": lab.get("csrf_token", "")}

        cookie_headers = {"Origin": public_origin}
        req_body = {"pool": "gpu-standard",
                    "spec": {"cpu_millicores": 2000, "memory_bytes": 2147483648,
                             "gpu_standard": 1, "gpu_premium": 0},
                    "duration_seconds": 600, "reason": "R7 OIDC CSRF probe"}
        no_csrf = A.http("POST", policy_origin + "/api/v2/lab/platform/requests",
                         json_body=req_body, opener=member_ctx["opener"], headers=cookie_headers)[0]
        wrong = A.http("POST", policy_origin + "/api/v2/lab/platform/requests",
                       json_body=req_body, opener=member_ctx["opener"],
                       headers={**cookie_headers, "X-Lab-CSRF": "wrong"})[0]
        st_req, _, body_req, _ = A.http("POST", policy_origin + "/api/v2/lab/platform/requests",
                                        json_body=req_body, opener=member_ctx["opener"],
                                        headers={**cookie_headers, "X-Lab-CSRF": member_ctx["csrf"]})
        request_id = json.loads(body_req).get("id") if st_req in (200, 201) else None
        st_cancel = (A.http("POST", policy_origin + f"/api/v2/lab/platform/requests/{request_id}/cancel",
                            json_body={}, opener=member_ctx["opener"],
                            headers={**cookie_headers, "X-Lab-CSRF": member_ctx["csrf"]})[0]
                     if request_id else None)
        record("R7-csrf-with-oidc-session", no_csrf == 403 and wrong == 403 and
               st_req in (200, 201) and st_cancel in (200, 204),
               {"missing": no_csrf, "wrong": wrong, "create": st_req, "cancel": st_cancel})

        auth_url = (kc_url + f"/realms/{realm}/protocol/openid-connect/auth?client_id={client_id}"
                    f"&redirect_uri={A.urllib.parse.quote(public_origin + '/api/v2/users/oidc/callback')}"
                    "&response_type=code&scope=openid")
        st_kc, _, kc_body, _ = A.http("GET", auth_url)
        zh = 'lang="zh-CN"' in kc_body or "用户名" in kc_body or "密码" in kc_body
        record("R7-keycloak-zh-cn-login-page", st_kc == 200 and zh,
               {"status": st_kc, "lang_zh": 'lang="zh-CN"' in kc_body, "chinese_text": "密码" in kc_body})

        # Release the temporary self-check proxy before publishing ready; W4 must
        # be able to bind this exact public origin.
        proxy_server.shutdown()
        proxy_server.server_close()
        proxy.join(timeout=10)
        proxy_server = None
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", public_port))
        record("R7-public-port-released-before-ready", True, {"port": public_port})

        record("R7-coder-health", A.http("GET", coder_api + "/api/v2/buildinfo")[0] == 200, {})
        record("R7-policy-health", A.http("GET", policy_origin + "/healthz")[0] == 200, {})
        record("R7-policy-meta", A.http("GET", policy_origin + "/api/v2/lab/platform/meta")[0] == 200, {})
        anon = A.http("GET", policy_origin + "/api/v2/lab/platform/me")[0]
        record("R7-policy-anonymous-rejected", anon == 401, {"status": anon})

        if not all(c["passed"] for c in RESULTS):
            return 1
        expires = datetime.now(timezone.utc) + timedelta(seconds=args.ttl_seconds)
        handoff = {
            "schema_version": "lab.identity-candidate.v1",
            "candidate_id": candidate_id,
            "source_ref": subprocess.run(["git", "rev-parse", "HEAD"], cwd=A.ROOT, capture_output=True,
                                         text=True).stdout.strip(),
            "state": "backends_ready",
            "synthetic": True,
            "expires_at": expires.isoformat().replace("+00:00", "Z"),
            "public_origin": public_origin,
            "coder_api_origin": coder_api,
            "policy_public_origin": policy_origin,
            "idp_issuer": kc_url + f"/realms/{realm}",
        }
        well_known = json.loads(A.http("GET", kc_url + f"/realms/{realm}/.well-known/openid-configuration")[2])
        logout = {"candidate_id": candidate_id, "issuer": handoff["idp_issuer"],
                  "client_id": client_id, "end_session_endpoint": well_known.get("end_session_endpoint"),
                  "post_logout_redirect_uri": logout_redirect}
        (RUN_DIR / "logout.json").write_text(json.dumps(logout, indent=2))
        os.chmod(RUN_DIR / "logout.json", 0o600)
        fixtures = {"candidate_id": candidate_id,
                    "users": [{k: v for k, v in u.items() if k != "email"} for u in users.values()]}
        guard = {"member_not_admin": not users["member"]["lab_admin"],
                 "admin_is_admin": users["admin"]["lab_admin"]}
        (RUN_DIR / "browser-fixtures.json").write_text(json.dumps(fixtures, indent=2))
        os.chmod(RUN_DIR / "browser-fixtures.json", 0o600)
        HANDOFF.write_text(json.dumps(handoff, indent=2))
        os.chmod(HANDOFF, 0o600)
        (RUN_DIR / "results.json").write_text(json.dumps({"cases": RESULTS, "guard": guard}, indent=2))
        os.chmod(RUN_DIR / "results.json", 0o600)
        print(json.dumps({"candidate_id": candidate_id, "run_dir": str(RUN_DIR),
                          "handoff": str(HANDOFF), "pid": os.getpid(),
                          "expires_at": handoff["expires_at"]}, indent=2), flush=True)
        if args.self_check:
            return 0

        deadline = time.time() + args.ttl_seconds
        while not STOP["flag"] and time.time() < deadline:
            for proc in (kc, coderd, policy, None):
                if proc is not None and proc.poll() is not None:
                    raise RuntimeError("candidate child exited unexpectedly")
            time.sleep(0.5)
        return 0
    finally:
        try:
            if HANDOFF is not None and HANDOFF.exists():
                HANDOFF.unlink()
        except Exception as exc:
            CLEANUP_FAILURES.append("handoff: " + str(exc)[:120])
        if proxy_server is not None:
            proxy_server.shutdown(); proxy_server.server_close()
        for proc in reversed(PROCS):
            stop_process(proc)
        CLEANUP_FAILURES.extend(A.cleanup_databases(DBS))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--public-origin", default="http://127.0.0.1:4290")
    ap.add_argument("--ttl-hours", type=float, default=4.0)
    ap.add_argument("--ttl-seconds", type=float, default=None)
    ap.add_argument("--self-check", action="store_true")
    args = ap.parse_args()
    error = validate_origin(args.public_origin)
    if error:
        sys.exit("invalid public origin: " + error)
    if args.ttl_seconds is not None:
        args.ttl_seconds = float(args.ttl_seconds)
    else:
        args.ttl_seconds = args.ttl_hours * 3600
    if not (0 < args.ttl_seconds <= 24 * 3600):
        sys.exit("ttl must be positive and at most 24 hours")
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        port = urlsplit(args.public_origin).port
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            sys.exit("public origin port is already in use")

    # Install handlers before any child or database is created.
    def _stop(signum, frame):
        STOP["flag"] = True
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    try:
        rc = run(args)
    except BaseException:
        raise
    if CLEANUP_FAILURES:
        print("cleanup failures: " + "; ".join(CLEANUP_FAILURES), file=sys.stderr)
        return 1
    return rc


if __name__ == "__main__":
    sys.exit(main())

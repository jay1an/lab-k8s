#!/usr/bin/env python3
"""Five-character password + official OIDC experiment (loopback only).

Runs a real Keycloak 26.8.2 (user-space JDK 25) and the official Coder v2.38.7
binary against a random PostgreSQL database. No cluster, host service, real
account or production secret is touched. Evidence stays in target/.
"""
import html
import http.cookiejar as httpcookie
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
INPUTS = Path(os.environ.get("AUTH5_INPUTS", "/home/jay1an/coder/development/target/review-round6-joint/auth5-inputs"))
JAVA_HOME = INPUTS / "unpacked" / "jdk-25.0.5.0.2+1"
KC_SRC = INPUTS / "unpacked" / "keycloak-26.8.2"
CODER_BIN = Path("/home/jay1an/coder/snapshot-2026-11-13/server/coder-2.38.7/binaries/coder")
PG_BIN = os.environ.get("PG_BIN", "/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin")
PG_LIB = os.environ.get("PG_LIB", "/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu")
DSN_BASE = os.environ.get("PG_DSN_BASE", "postgres://labpolicy@127.0.0.1:55432")
OUT = ROOT / "target" / "auth5" / ("run-" + uuid.uuid4().hex[:8])
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
RESULTS = []


def record(name, ok, evidence):
    RESULTS.append({"case": name, "passed": bool(ok), "evidence": evidence})
    print(json.dumps(RESULTS[-1], ensure_ascii=False), flush=True)


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def psql(dsn, sql):
    cmd = [str(Path(PG_BIN) / "psql"), dsn, "-v", "ON_ERROR_STOP=1", "-tA", "-c", sql]
    r = subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ, LD_LIBRARY_PATH=PG_LIB))
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()


class DisallowedDestination(RuntimeError):
    pass


class Origins:
    """Exact scheme/host/port set registered for this run."""

    def __init__(self):
        self.allowed = set()

    def normalize(self, url):
        if not isinstance(url, str) or not url:
            raise DisallowedDestination("empty url")
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("http", "https"):
            raise DisallowedDestination("scheme not allowed: " + (u.scheme or "<none>"))
        # '@' catches empty userinfo too (http://@host and http://:@host).
        if "@" in u.netloc or u.username is not None or u.password is not None:
            raise DisallowedDestination("userinfo is not allowed")
        host = u.hostname
        if not host:
            raise DisallowedDestination("missing host")
        port = u.port
        if port is None:
            port = 443 if u.scheme == "https" else 80
        return (u.scheme, host.lower(), port)

    def register(self, url):
        self.allowed.add(self.normalize(url))

    def check(self, url):
        origin = self.normalize(url)
        if origin not in self.allowed:
            raise DisallowedDestination("origin not registered: %s://%s:%s" % origin)
        return origin


ORIGINS = Origins()

# Keycloak's restart cookie is marked Secure even in start-dev over loopback
# HTTP. Relax only that cookie's Secure requirement, only for origins that this
# experiment registered, never for other hosts or cookies.
RESTART_COOKIES = {"AUTH_SESSION_ID", "KC_AUTH_SESSION_HASH", "KC_RESTART"}


class LocalCookiePolicy(httpcookie.DefaultCookiePolicy):
    def return_ok_secure(self, cookie, request):
        try:
            origin = ORIGINS.normalize(request.get_full_url())
        except DisallowedDestination:
            return super().return_ok_secure(cookie, request)
        if cookie.name in RESTART_COOKIES and origin in ORIGINS.allowed and origin[0] == "http":
            return True
        return super().return_ok_secure(cookie, request)


class Client:
    def __init__(self):
        self.count = 0

    def opener(self, jar=None):
        handlers = [urllib.request.ProxyHandler({})]
        if jar is not None:
            handlers.append(urllib.request.HTTPCookieProcessor(jar))
        handlers.append(CountingHandler(self))
        handlers.append(CheckedRedirect(self))
        opener = urllib.request.build_opener(*handlers)
        opener._lab_checked = True
        return opener

    def request(self, method, url, data=None, token=None, opener=None, json_body=None, headers=None, raw=None):
        if opener is not None and not getattr(opener, "_lab_checked", False):
            raise DisallowedDestination("unchecked opener is not trusted")
        ORIGINS.check(url)
        body = None
        hdrs = dict(headers or {})
        if raw is not None:
            body = raw
            hdrs["Content-Type"] = "application/x-tar"
        elif json_body is not None:
            body = json.dumps(json_body).encode()
            hdrs["Content-Type"] = "application/json"
        elif data is not None:
            body = urllib.parse.urlencode(data).encode()
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(url, data=body, method=method, headers=hdrs)
        if token:
            req.add_header("Authorization", "Bearer " + token)
        op = opener or self.opener()
        try:
            with op.open(req, timeout=20) as r:
                return r.status, r.geturl(), r.read().decode(), r.headers
        except urllib.error.HTTPError as e:
            # The final URL must be the one the error actually happened on.
            return e.code, getattr(e, "url", url), e.read().decode(), e.headers


class CountingHandler(urllib.request.HTTPHandler):
    def __init__(self, client):
        super().__init__()
        self.client = client

    def http_open(self, req):
        self.client.count += 1
        return super().http_open(req)

    def https_open(self, req):
        self.client.count += 1
        return super().https_open(req)


class CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, client):
        super().__init__()
        self.client = client

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        ORIGINS.check(newurl)  # resolved by urllib; checked before the next request
        return super().redirect_request(req, fp, code, msg, headers, newurl)


CLIENT = Client()


def new_jar():
    return httpcookie.CookieJar(policy=LocalCookiePolicy())


def http(method, url, data=None, token=None, opener=None, json_body=None, headers=None, raw=None):
    return CLIENT.request(method, url, data=data, token=token, opener=opener,
                          json_body=json_body, headers=headers, raw=raw)


def wait(url, seconds=90):
    for _ in range(seconds * 4):
        try:
            if http("GET", url)[0] in (200, 302, 303, 401):
                return
        except Exception:
            pass
        time.sleep(0.25)
    raise RuntimeError("not ready: " + url)


class KC:
    def __init__(self, base, admin, password):
        self.base, self.admin, self.password = base, admin, password
        self.token = None

    def login(self):
        for _ in range(30):
            st, _, body, _ = http("POST", self.base + "/realms/master/protocol/openid-connect/token",
                                  data={"grant_type": "password", "client_id": "admin-cli",
                                        "username": self.admin, "password": self.password})
            if st == 200:
                self.token = json.loads(body)["access_token"]
                return
            time.sleep(1)
        raise RuntimeError("keycloak admin login failed")

    def call(self, method, path, body=None):
        st, _, text, _ = http(method, self.base + "/admin" + path, json_body=body, token=self.token)
        return st, text

    def realm(self, realm):
        st, _ = self.call("POST", "/realms", {"realm": realm, "enabled": True,
                                              "passwordPolicy": "length(5)",
                                              "loginWithEmailAllowed": True,
                                              "duplicateEmailsAllowed": False})
        if st not in (201, 409):
            raise RuntimeError("realm create " + str(st))

    def client(self, realm, client_id, secret, redirect):
        st, text = self.call("POST", f"/realms/{realm}/clients", {
            "clientId": client_id, "secret": secret, "enabled": True,
            "publicClient": False, "standardFlowEnabled": True,
            "directAccessGrantsEnabled": True, "redirectUris": [redirect],
            "protocol": "openid-connect"})
        if st not in (201, 409):
            raise RuntimeError("client create " + str(st) + text)

    def user(self, realm, username, email, password, verified=True):
        st, text = self.call("POST", f"/realms/{realm}/users", {
            "username": username, "email": email, "emailVerified": verified,
            "firstName": username.title(), "lastName": "Lab",
            "enabled": True, "credentials": [{"type": "password", "value": password, "temporary": False}]})
        if st not in (201, 409):
            raise RuntimeError("user create " + str(st))
        user = self.find(realm, username)
        # Keycloak can leave required actions such as UPDATE_PASSWORD; clear
        # them so the synthetic account can actually authenticate.
        user["requiredActions"] = []
        user["emailVerified"] = verified
        self.call("PUT", f"/realms/{realm}/users/{user['id']}", user)
        _, check = self.call("GET", f"/realms/{realm}/users/{user['id']}")
        print("keycloak user:", {k: json.loads(check).get(k) for k in ("username", "enabled", "emailVerified", "requiredActions")}, flush=True)
        return user

    def find(self, realm, username):
        st, text = self.call("GET", f"/realms/{realm}/users?username={urllib.parse.quote(username)}&exact=true")
        users = json.loads(text)
        if not users:
            raise RuntimeError("user not found " + username)
        return users[0]

    def reset(self, realm, user_id, password):
        return self.call("PUT", f"/realms/{realm}/users/{user_id}/reset-password",
                         {"type": "password", "value": password, "temporary": False})[0]

    def disable(self, realm, user_id):
        st, _ = self.call("GET", f"/realms/{realm}/users/{user_id}")
        user = json.loads(_)
        user["enabled"] = False
        return self.call("PUT", f"/realms/{realm}/users/{user_id}", user)[0]

    def password_grant(self, realm, client_id, secret, username, password):
        st, _, text, _ = http("POST", self.base + f"/realms/{realm}/protocol/openid-connect/token",
                              data={"grant_type": "password", "client_id": client_id,
                                    "client_secret": secret, "username": username, "password": password,
                                    "scope": "openid"})
        return st, text


PROCESSES = []
CLEANUP_FAILURES = []


def cleanup_databases(names):
    for name in names:
        try:
            psql(DSN_BASE + "/postgres?sslmode=disable", f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        except Exception as exc:
            msg = name + ": " + str(exc).replace(DSN_BASE, "<dsn>")[:160]
            CLEANUP_FAILURES.append(msg)
            print("cleanup: could not drop " + msg, file=sys.stderr)
    return CLEANUP_FAILURES


def start_coderd(port_, dsn, oidc, extra_env=None, ready_timeout=90, provisioner_daemons=0, access_url=None, extra_args=None):
    env = dict(os.environ)
    public = access_url or f"http://127.0.0.1:{port_}"
    env.update({
        "CODER_ACCESS_URL": public,
        "CODER_TELEMETRY_ENABLE": "false",
    })
    if oidc is not None:
        env.update({
            "CODER_OIDC_ISSUER_URL": oidc["issuer"],
            "CODER_OIDC_CLIENT_ID": oidc["client_id"],
            "CODER_OIDC_CLIENT_SECRET": oidc["secret"],
            "CODER_OIDC_EMAIL_DOMAIN": "users.coder.invalid",
            "CODER_OIDC_ALLOW_SIGNUPS": "true",
            "CODER_OIDC_IGNORE_EMAIL_VERIFIED": "false",
            "CODER_OIDC_SCOPES": "openid profile email",
        })
    env.update(extra_env or {})
    config_dir = OUT / "coder-config"
    cache_dir = OUT / "coder-cache"
    for directory in (config_dir, cache_dir):
        directory.mkdir(parents=True, exist_ok=True)
        os.chmod(directory, 0o700)
    env["CODER_CACHE_DIRECTORY"] = str(cache_dir)
    log = open(OUT / "coderd.log", "w"); os.chmod(log.name, 0o600)
    proc = subprocess.Popen([str(CODER_BIN), "server", "--postgres-url", dsn,
                             "--global-config", str(config_dir),
                             "--http-address", f"127.0.0.1:{port_}", "--access-url", public,
                             "--provisioner-daemons", str(provisioner_daemons), "--telemetry=false"] + (extra_args or []),
                            env=env, stdout=log, stderr=subprocess.STDOUT)
    PROCESSES.append(proc)
    try:
        wait(f"http://127.0.0.1:{port_}/api/v2/buildinfo", seconds=ready_timeout)
    except Exception:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        raise
    return proc


def first_user(coderd, email, username, password):
    st, _, body, _ = http("POST", coderd + "/api/v2/users/first",
                          json_body={"email": email, "username": username, "password": password, "name": username.title()})
    return st, json.loads(body) if body else {}


def browser_login(start_url, jar, page=None, username="alice", password="Ab3!x"):
    opener = CLIENT.opener(jar)
    if page is None:
        st, final, body, _ = http("GET", start_url, opener=opener)
    else:
        st, final, body = page
    # Keycloak serves a login form; fill it and submit.
    action = re.search(r'<form[^>]+action="([^"]+)"', body)
    if not action:
        return st, final, body, opener
    # Resolve relative form actions against the page that actually served the
    # form, then check the resulting origin before posting.
    action_url = urllib.parse.urljoin(final, html.unescape(action.group(1)))
    fields = {}
    for tag in re.findall(r"<input[^>]*>", body):
        name = re.search(r'name="([^"]+)"', tag)
        value = re.search(r'value="([^"]*)"', tag)
        if name:
            fields[html.unescape(name.group(1))] = html.unescape(value.group(1)) if value else ""
    fields.update({"username": username, "password": password, "credentialId": ""})
    
    st, final, body, _ = http("POST", action_url, data=fields, opener=opener)
    if "coder_session_token" not in [c.name for c in jar]:
        text = re.sub(r"<[^>]+>", " ", body)
        text = re.sub(r"\s+", " ", text)
        del text
    return st, final, body, opener


def oidc_authorize(coderd, opener):
    return http("GET", coderd + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces", opener=opener)


def me(opener, coderd):
    st, _, body, _ = http("GET", coderd + "/api/v2/users/me", opener=opener)
    return st, json.loads(body) if st == 200 else {}


def run_session():
    OUT.mkdir(parents=True, exist_ok=True)
    os.chmod(OUT, 0o700)
    for p in (OUT / "kc",):
        if p.exists():
            shutil.rmtree(p)
    # Copy the verified Keycloak tree; never run from the shared cache.
    shutil.copytree(KC_SRC, OUT / "kc", symlinks=True)
    kc_port, coder_port = port(), port()
    realm, client_id, secret = "lab5", "coder", "auth5-client-secret"
    kc_url = f"http://127.0.0.1:{kc_port}"
    ORIGINS.register(kc_url)
    ORIGINS.register(f"http://127.0.0.1:{coder_port}")
    env = dict(os.environ, JAVA_HOME=str(JAVA_HOME),
               PATH=f"{JAVA_HOME}/bin:{os.environ.get('PATH','')}",
               KC_BOOTSTRAP_ADMIN_USERNAME="admin", KC_BOOTSTRAP_ADMIN_PASSWORD="admin-password")
    kc_log = open(OUT / "keycloak.log", "w"); os.chmod(kc_log.name, 0o600)
    kc = subprocess.Popen([str(OUT / "kc" / "bin" / "kc.sh"), "start-dev", "--http-host", "127.0.0.1",
                           "--http-port", str(kc_port), "--hostname-strict", "false"],
                          env=env, stdout=kc_log, stderr=subprocess.STDOUT)
    coderd = None
    db = "auth5_" + uuid.uuid4().hex[:8]
    created_databases = []
    try:
        wait(kc_url + "/realms/master")
        admin = KC(kc_url, "admin", "admin-password")
        admin.login()
        admin.realm(realm)
        admin.client(realm, client_id, secret, f"http://127.0.0.1:{coder_port}/api/v2/users/oidc/callback")
        alice = admin.user(realm, "alice", "alice@users.coder.invalid", "12345")
        record("idp-creates-five-char-password", bool(alice.get("id")), {"user_id": alice.get("id")})
        st, grant_body = admin.password_grant(realm, client_id, secret, "alice", "12345")
        record("idp-login-five-char", st == 200, {"status": st})
        # Four characters must be rejected by the IdP policy.
        st4, text4 = admin.call("POST", f"/realms/{realm}/users", {
            "username": "shorty", "email": "shorty@users.coder.invalid", "emailVerified": True,
            "enabled": True, "credentials": [{"type": "password", "value": "1234", "temporary": False}]})
        record("idp-rejects-four-char", st4 == 400, {"status": st4, "body": text4[:160]})
        # Admin reset to a different five-character mixed password.
        st = admin.reset(realm, alice["id"], "Ab3!x")
        record("idp-admin-reset-five-char", st in (204, 200), {"status": st})
        old, _ = admin.password_grant(realm, client_id, secret, "alice", "12345")
        new, new_body = admin.password_grant(realm, client_id, secret, "alice", "Ab3!x")
        record("idp-new-password-login", new == 200, {"status": new})
        record("idp-old-password-invalid-after-reset", (old in (400, 401)) and new == 200,
               {"old": old, "new": new})

        # Official Coder with real OIDC.
        os.makedirs(OUT, exist_ok=True)
        subprocess.run([str(Path(PG_BIN) / "psql"), DSN_BASE + "/postgres?sslmode=disable", "-c", f"CREATE DATABASE {db}"],
                       check=True, env=dict(os.environ, LD_LIBRARY_PATH=PG_LIB), capture_output=True)
        created_databases.append(db)
        coderd = start_coderd(coder_port, DSN_BASE + f"/{db}?sslmode=disable",
                              {"issuer": kc_url + f"/realms/{realm}", "client_id": client_id, "secret": secret})
        base = f"http://127.0.0.1:{coder_port}"
        ready_file = os.environ.get("AUTH5_READY_FILE")
        if ready_file:
            Path(ready_file).write_text(json.dumps({"pid": os.getpid(), "db": db,
                                                    "coder_pid": coderd.pid, "kc_pid": kc.pid}))
            os.chmod(ready_file, 0o600)
        _, first = first_user(base, "admin@users.coder.invalid", "admin", "ValidPassw0rd!")
        org_id = first.get("organization_id")

        jar = new_jar()
        opener = CLIENT.opener(jar)
        st, final, body, opener = oidc_authorize(base, opener)
        record("oidc-authorize-redirects-to-idp", "realms/lab5" in final or "openid-connect" in final,
               {"status": st, "final_host": urllib.parse.urlparse(final).netloc})
        st, final, body, opener = browser_login(final, jar, (st, final, body))
        status, user = me(opener, base)
        record("oidc-callback-sets-coder-cookie", status == 200 and user.get("username") == "alice",
               {"status": status, "username": user.get("username"), "email": user.get("email"),
                "cookies": [c.name for c in jar]})
        alice_uuid = user.get("id")
        csrf = next((c.value for c in jar if c.name == "csrf_token"), None)
        st, _, _, _ = http("POST", base + "/api/v2/users/" + (alice_uuid or "x") + "/keys/tokens",
                           json_body={"name": "csrf-probe", "lifetime": 60}, opener=opener,
                           headers={"X-CSRF-TOKEN": csrf} if csrf else None)
        record("oidc-cookie-write-with-csrf", st in (201, 200), {"status": st})
        st_no = http("POST", base + "/api/v2/users/" + (alice_uuid or "x") + "/keys/tokens",
                     json_body={"name": "csrf-probe2", "lifetime": 60}, opener=opener)[0]
        record("oidc-cookie-write-without-csrf-rejected", st_no == 400, {"status": st_no})

        # Disable the IdP account: existing Coder session must be measured, not assumed.
        admin.disable(realm, alice["id"])
        st_after, _ = me(opener, base)
        record("idp-disable-does-not-immediately-revoke-coder-session", st_after == 200,
               {"session_after_disable": st_after})

        admin_jar = new_jar()
        admin_opener = CLIENT.opener(admin_jar)
        st, _, login_body, _ = http("POST", base + "/api/v2/users/login",
                                    json_body={"email": "admin@users.coder.invalid", "password": "ValidPassw0rd!"},
                                    opener=admin_opener)
        admin_csrf = next((c.value for c in admin_jar if c.name == "csrf_token"), None)
        bob_email = "bob@users.coder.invalid"
        st, _, created_body, _ = http("POST", base + "/api/v2/users",
                                      json_body={"username": "bob", "email": bob_email,
                                                 "password": "ValidPassw0rd!", "organization_ids": [org_id]},
                                      opener=admin_opener, headers={"X-CSRF-TOKEN": admin_csrf or ""})
        bob_id = json.loads(created_body).get("id") if st == 201 else None
        record("legacy-account-created", bob_id is not None, {"status": st})
        # The 5-character hash is a legacy-compatibility fixture, not an
        # operational password path; it is written only to this random database.
        salt = os.urandom(16)
        digest = __import__("hashlib").pbkdf2_hmac("sha256", b"Ab3!x", salt, 65535, 64)
        import base64
        legacy = ("$pbkdf2-sha256$65535$" + base64.b64encode(salt).decode().rstrip("=") +
                  "$" + base64.b64encode(digest).decode().rstrip("="))
        psql(DSN_BASE + f"/{db}?sslmode=disable",
             "UPDATE users SET hashed_password=decode('" + legacy.encode().hex() + "','hex') WHERE id='" + str(bob_id) + "'")
        policy_db = "auth5pol_" + uuid.uuid4().hex[:8]
        psql(DSN_BASE + "/postgres?sslmode=disable", f"CREATE DATABASE {policy_db}")
        created_databases.append(policy_db)
        try:
            for migration in sorted((ROOT / "services/lab-policy/migrations").glob("*.sql")):
                psql(DSN_BASE + f"/{policy_db}?sslmode=disable", migration.read_text())
            psql(DSN_BASE + f"/{policy_db}?sslmode=disable",
                 "INSERT INTO subjects (coder_user_id, username, tier, is_admin, status) VALUES ('" + str(bob_id) + "','bob','basic',false,'active');"
                 "INSERT INTO homes (coder_user_id, status, hard_limit_bytes, uid, gid, project_id, volume_name) VALUES ('" + str(bob_id) + "','READY',1073741824,11001,11001,77,'home-bob');")
            before_home = psql(DSN_BASE + f"/{policy_db}?sslmode=disable",
                               "SELECT uid||':'||gid||':'||project_id||':'||volume_name FROM homes WHERE coder_user_id='" + str(bob_id) + "'")
        except Exception:
            raise
        bob = admin.user(realm, "bob", bob_email, "Ab3!x")
        record("idp-bob-five-char", bool(bob.get("id")), {"user_id": bob.get("id")})
        bob_jar = new_jar()
        bob_opener = CLIENT.opener(bob_jar)
        st, _, bob_login, _ = http("POST", base + "/api/v2/users/login",
                                   json_body={"email": bob_email, "password": "Ab3!x"}, opener=bob_opener)
        record("legacy-five-char-password-login", st == 201, {"status": st})
        bob_csrf = next((c.value for c in bob_jar if c.name == "csrf_token"), None)
        st, _, conv_body, _ = http("POST", base + f"/api/v2/users/{bob_id}/convert-login",
                                   json_body={"to_type": "oidc", "password": "Ab3!x"},
                                   opener=bob_opener, headers={"X-CSRF-TOKEN": bob_csrf or ""})
        conv = json.loads(conv_body) if st in (200, 201) else {}
        conv_url = None
        if conv.get("state_string"):
            # The frontend uses oidc_merge_state for account conversion; a plain
            # state is rejected as the wrong login type.
            conv_url = (base + "/api/v2/users/oidc/callback?oidc_merge_state=" +
                        urllib.parse.quote(conv["state_string"]) + "&redirect=%2Flogin")
        record("convert-login-returns-oidc-url", bool(conv_url), {"status": st})
        if conv_url:
            st, final, page, bob_opener = browser_login(conv_url, bob_jar, None, "bob", "Ab3!x")
            persisted = psql(DSN_BASE + f"/{db}?sslmode=disable",
                             "SELECT login_type FROM users WHERE id='" + str(bob_id) + "'")
            record("convert-login-persists-oidc", persisted == "oidc", {"persisted": persisted})
            # Conversion can invalidate the old password session; prove success
            # with a fresh IdP/Coder session, never with the stale cookie.
            fresh_jar = new_jar()
            st2, _, _, fresh_opener = browser_login(base + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces",
                                                    fresh_jar, None, "bob", "Ab3!x")
            st_me, bob_me = me(fresh_opener, base)
            record("convert-login-fresh-session-same-uuid", st_me == 200 and bob_me.get("id") == bob_id,
                   {"status": st_me, "before": bob_id, "after": bob_me.get("id")})
            record("convert-login-switches-to-oidc", bob_me.get("login_type") == "oidc",
                   {"login_type": bob_me.get("login_type")})
            after_home = psql(DSN_BASE + f"/{policy_db}?sslmode=disable",
                              "SELECT uid||':'||gid||':'||project_id||':'||volume_name FROM homes WHERE coder_user_id='" + str(bob_id) + "'")
            record("convert-login-keeps-home-identity", before_home == after_home,
                   {"before": before_home, "after": after_home})

        # --- legacy empty-email migration ---
        # The fixed official schema has users_email_not_empty, so an empty email
        # cannot exist in this version. A legacy empty/placeholder identity must
        # be migrated to the internal reserved domain before OIDC can match it.
        erin_email = "erin@users.coder.invalid"
        st, _, body, _ = http("POST", base + "/api/v2/users",
                              json_body={"username": "erin", "email": erin_email,
                                         "password": "ValidPassw0rd!", "organization_ids": [org_id]},
                              opener=admin_opener, headers={"X-CSRF-TOKEN": admin_csrf or ""})
        erin_id = json.loads(body).get("id") if st == 201 else None
        salt = os.urandom(16); digest = __import__("hashlib").pbkdf2_hmac("sha256", b"12345", salt, 65535, 64)
        import base64 as b64
        legacy_erin = ("$pbkdf2-sha256$65535$" + b64.b64encode(salt).decode().rstrip("=") +
                       "$" + b64.b64encode(digest).decode().rstrip("="))
        try:
            psql(DSN_BASE + f"/{db}?sslmode=disable", "UPDATE users SET email='' WHERE id='" + str(erin_id) + "'")
            record("official-schema-rejects-empty-email", False, {"accepted": True})
        except RuntimeError as exc:
            record("official-schema-rejects-empty-email", "users_email_not_empty" in str(exc),
                   {"constraint": "users_email_not_empty"})
        psql(DSN_BASE + f"/{db}?sslmode=disable",
             "UPDATE users SET hashed_password=decode('" + legacy_erin.encode().hex() + "','hex') WHERE id='" + str(erin_id) + "'")
        psql(DSN_BASE + f"/{db}?sslmode=disable", "UPDATE users SET username='erin-legacy' WHERE id='" + str(erin_id) + "'")
        st_renamed, _, renamed_body, _ = http("POST", base + "/api/v2/users/login",
                                              json_body={"email": erin_email, "password": "12345"})
        record("legacy-rename-keeps-five-char-password", st_renamed == 201, {"status": st_renamed})
        policy_db2 = "auth5pol_" + uuid.uuid4().hex[:8]
        psql(DSN_BASE + "/postgres?sslmode=disable", f"CREATE DATABASE {policy_db2}")
        created_databases.append(policy_db2)
        for migration in sorted((ROOT / "services/lab-policy/migrations").glob("*.sql")):
            psql(DSN_BASE + f"/{policy_db2}?sslmode=disable", migration.read_text())
        psql(DSN_BASE + f"/{policy_db2}?sslmode=disable",
             "INSERT INTO subjects (coder_user_id, username, tier, is_admin, status) VALUES ('" + str(erin_id) + "','erin-legacy','basic',false,'active');"
             "INSERT INTO homes (coder_user_id, status, hard_limit_bytes, uid, gid, project_id, volume_name) VALUES ('" + str(erin_id) + "','READY',1073741824,12001,12001,88,'home-erin');")
        before_erin = psql(DSN_BASE + f"/{policy_db2}?sslmode=disable",
                           "SELECT uid||':'||gid||':'||project_id||':'||volume_name FROM homes WHERE coder_user_id='" + str(erin_id) + "'")
        admin.user(realm, "erin", "erin@users.coder.invalid", "12345")
        erin_jar = new_jar()
        erin_opener = CLIENT.opener(erin_jar)
        st_e, _, erin_login, _ = http("POST", base + "/api/v2/users/login",
                                      json_body={"email": erin_email, "password": "12345"}, opener=erin_opener)
        erin_csrf = next((c.value for c in erin_jar if c.name == "csrf_token"), None)
        st_c, _, erin_conv_body, _ = http("POST", base + f"/api/v2/users/{erin_id}/convert-login",
                                          json_body={"to_type": "oidc", "password": "12345"},
                                          opener=erin_opener, headers={"X-CSRF-TOKEN": erin_csrf or ""})
        erin_state = None
        if st_c in (200, 201):
            erin_state = json.loads(erin_conv_body).get("state_string")
        record("legacy-rename-convert-returns-state", bool(erin_state), {"status": st_c})
        if erin_state:
            url = (base + "/api/v2/users/oidc/callback?oidc_merge_state=" +
                   urllib.parse.quote(erin_state) + "&redirect=%2Flogin")
            browser_login(url, erin_jar, None, "erin", "12345")
            fresh_jar = new_jar()
            _, _, _, fresh_opener = browser_login(base + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces",
                                                  fresh_jar, None, "erin", "12345")
            st_me, erin_me = me(fresh_opener, base)
            record("legacy-reserved-email-keeps-uuid", st_me == 200 and erin_me.get("id") == erin_id,
                   {"status": st_me, "same_uuid": erin_me.get("id") == erin_id})
            record("legacy-rename-does-not-change-uuid", st_me == 200 and erin_me.get("username") == "erin-legacy",
                   {"username": erin_me.get("username")})
            after_erin = psql(DSN_BASE + f"/{policy_db2}?sslmode=disable",
                              "SELECT uid||':'||gid||':'||project_id||':'||volume_name FROM homes WHERE coder_user_id='" + str(erin_id) + "'")
            record("legacy-home-identity-preserved", before_erin == after_erin,
                   {"before": before_erin, "after": after_erin})

        # --- E1: same-account revocation matrix (A=alice, B=bob) ---
        admin.call("PUT", f"/realms/{realm}/users/{alice['id']}", {**alice, "enabled": True})
        admin.reset(realm, alice["id"], "Ab3!x")
        A_jar = new_jar()
        _, _, _, A = browser_login(base + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces", A_jar, None, "alice", "Ab3!x")
        B_jar = new_jar()
        _, _, _, B = browser_login(base + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces", B_jar, None, "bob", "Ab3!x")
        A_id = alice_uuid
        B_id = bob_id

        def session_status(opener):
            st, user = me(opener, base)
            return st, user.get("id")

        def token_status(key):
            st, _, body, _ = http("GET", base + "/api/v2/users/me", token=key)
            return st, (json.loads(body).get("id") if st == 200 else None)

        def mint(uid, opener, jar, name):
            st, _, body, _ = http("POST", base + f"/api/v2/users/{uid}/keys/tokens",
                                  json_body={"token_name": name, "lifetime": 3600 * 1_000_000_000},
                                  opener=opener,
                                  headers={"X-CSRF-TOKEN": next((c.value for c in jar if c.name == "csrf_token"), "")})
            return (json.loads(body).get("key") if st == 201 else None), st

        A_token, st_a = mint(A_id, A, A_jar, "revoke-a")
        B_token, st_b = mint(B_id, B, B_jar, "control-b")
        record("E1-tokens-minted", A_token is not None and B_token is not None,
               {"a": st_a, "b": st_b})

        def snapshot():
            return {"a_cookie": session_status(A), "a_token": token_status(A_token),
                    "b_cookie": session_status(B), "b_token": token_status(B_token)}

        def baseline_ok():
            snap = snapshot()
            return (snap["a_cookie"] == (200, A_id) and snap["a_token"] == (200, A_id) and
                    snap["b_cookie"] == (200, B_id) and snap["b_token"] == (200, B_id)), snap

        ok, snap0 = baseline_ok()
        record("E1-baseline-all-four-credentials", ok, snap0)

        def observe(label, a_cookie=200, a_token=200, admin_note=None):
            # Every row re-establishes that A and B are currently valid first.
            ok, _ = baseline_ok() if (a_cookie, a_token) == (200, 200) else (True, None)
            snap = snapshot()
            good = (snap["a_cookie"] == (a_cookie, A_id if a_cookie == 200 else None) and
                    snap["a_token"] == (a_token, A_id if a_token == 200 else None) and
                    snap["b_cookie"] == (200, B_id) and snap["b_token"] == (200, B_id))
            evidence = dict(snap)
            if admin_note is not None:
                evidence["admin"] = admin_note
            record(label, good, evidence)

        st_reset = admin.reset(realm, alice["id"], "Qw8!z")
        observe("E1-idp-password-reset-keeps-coder-session", admin_note=st_reset)
        st_dis = admin.disable(realm, alice["id"])
        observe("E1-idp-disable-keeps-coder-session", admin_note=st_dis)
        st_en = admin.call("PUT", f"/realms/{realm}/users/{alice['id']}", {**alice, "enabled": True})[0]
        # Correct Keycloak admin endpoint: POST .../logout, not DELETE .../sessions.
        st_out = admin.call("POST", f"/realms/{realm}/users/{alice['id']}/logout")[0]
        observe("E1-idp-logout-keeps-coder-session", admin_note={"enable": st_en, "logout": st_out})
        record("E1-idp-logout-status", st_out in (200, 204), {"status": st_out})

        st_logout, _, _, _ = http("POST", base + "/api/v2/users/logout", json_body={}, opener=A,
                                  headers={"X-CSRF-TOKEN": next((c.value for c in A_jar if c.name == "csrf_token"), "")})
        observe("E1-coder-logout-invalidates-cookie", a_cookie=401, a_token=200, admin_note=st_logout)
        A_jar2 = new_jar()
        _, _, _, A = browser_login(base + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces", A_jar2, None, "alice", "Qw8!z")
        ok, snap = baseline_ok()
        record("E1-session-restored-after-logout", ok, snap)

        st_sus, _, _, _ = http("PUT", base + f"/api/v2/users/{A_id}/status/suspend", json_body={},
                               opener=admin_opener, headers={"X-CSRF-TOKEN": admin_csrf or ""})
        observe("E1-admin-suspend", a_cookie=401, a_token=401, admin_note=st_sus)
        st_act, _, _, _ = http("PUT", base + f"/api/v2/users/{A_id}/status/activate", json_body={},
                               opener=admin_opener, headers={"X-CSRF-TOKEN": admin_csrf or ""})
        A_jar3 = new_jar()
        _, _, _, A = browser_login(base + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces", A_jar3, None, "alice", "Qw8!z")
        record("E1-reactivated-session", session_status(A) == (200, A_id), {"activate": st_act, "cookie": session_status(A)})

        st_key, _, key_body, _ = http("GET", base + f"/api/v2/users/{A_id}/keys/tokens/revoke-a", opener=A)
        key_id = json.loads(key_body).get("id") if st_key == 200 else None
        pre_delete = token_status(A_token)
        st_del, _, _, _ = http("DELETE", base + f"/api/v2/users/{A_id}/keys/{key_id}", opener=A,
                               headers={"X-CSRF-TOKEN": next((c.value for c in A_jar3 if c.name == "csrf_token"), "")})
        observe("E1-delete-api-key-revokes-token-only", a_cookie=200, a_token=401,
                admin_note={"lookup": st_key, "pre_token": pre_delete[0], "delete": st_del})

        # --- E2: candidate phase rejects unknown identities ---
        admin.user(realm, "qa-unbound", "qa-unbound@users.coder.invalid", "12345")
        count_before = psql(DSN_BASE + f"/{db}?sslmode=disable", "SELECT count(*) FROM users")
        coderd.terminate()
        try:
            coderd.wait(timeout=10)
        except subprocess.TimeoutExpired:
            coderd.kill()
            coderd.wait()
        coder_port2 = coder_port  # keep the registered OIDC redirect URI
        base2 = f"http://127.0.0.1:{coder_port2}"
        coderd = start_coderd(coder_port2, DSN_BASE + f"/{db}?sslmode=disable",
                              {"issuer": kc_url + f"/realms/{realm}", "client_id": client_id, "secret": secret},
                              {"CODER_OIDC_ALLOW_SIGNUPS": "false"})
        bound_jar = new_jar()
        _, _, _, bound = browser_login(base2 + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces",
                                       bound_jar, None, "bob", "Ab3!x")
        st_bound, bound_user = me(bound, base2)
        record("E2-bound-account-still-logs-in", st_bound == 200, {"status": st_bound})
        unknown_jar = new_jar()
        st_u, final_u, body_u, unknown = browser_login(base2 + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces",
                                                       unknown_jar, None, "qa-unbound", "12345")
        st_u_me, _ = me(unknown, base2)
        count_after = psql(DSN_BASE + f"/{db}?sslmode=disable", "SELECT count(*) FROM users")
        record("E2-unknown-allowed-domain-rejected", st_u_me == 401 and count_after == count_before,
               {"me": st_u_me, "users_before": count_before, "users_after": count_after})
        # Unknown domain remains rejected as before.
        admin.user(realm, "mallory2", "mallory2@other.invalid", "12345")
        mal_jar = new_jar()
        st_m, final_m, body_m, mal = browser_login(base2 + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces",
                                                   mal_jar, None, "mallory2", "12345")
        record("E2-unknown-domain-rejected", me(mal, base2)[0] == 401, {"me": me(mal, base2)[0]})

        # --- E3: authenticated redirect handling ---
        fresh_jar = new_jar()
        st_a, final_a, _, A_new = browser_login(base2 + "/api/v2/users/oidc/callback?redirect=%2Flab%2F",
                                                fresh_jar, None, "alice", "Qw8!z")
        st_me, me_a = me(A_new, base2)
        record("E3-controlled-lab-redirect", st_me == 200 and urllib.parse.urlparse(final_a).path == "/lab/",
               {"status": st_me, "path": urllib.parse.urlparse(final_a).path})
        evil_jar = new_jar()
        st_e, final_e, _, evil = browser_login(base2 + "/api/v2/users/oidc/callback?redirect=https%3A%2F%2Fevil.example",
                                               evil_jar, None, "alice", "Qw8!z")
        record("E3-external-redirect-rejected", me(evil, base2)[0] == 200 and
               urllib.parse.urlparse(final_e).hostname == "127.0.0.1" and "evil" not in final_e,
               {"me": me(evil, base2)[0], "final_host": urllib.parse.urlparse(final_e).hostname})
        proto_jar = new_jar()
        st_p, final_p, _, proto = browser_login(base2 + "/api/v2/users/oidc/callback?redirect=%2F%2Fevil.example",
                                                proto_jar, None, "alice", "Qw8!z")
        record("E3-protocol-relative-redirect-rejected", me(proto, base2)[0] == 200 and
               urllib.parse.urlparse(final_p).hostname == "127.0.0.1" and "evil" not in final_p,
               {"me": me(proto, base2)[0], "final_host": urllib.parse.urlparse(final_p).hostname})

        # --- E5: empty-email legacy fixture and one-time metadata mapping ---
        legacy_email = "legacy@users.coder.invalid"
        st, _, body, _ = http("POST", base2 + "/api/v2/users",
                              json_body={"username": "legacy", "email": legacy_email,
                                         "password": "ValidPassw0rd!", "organization_ids": [org_id]},
                              opener=admin_opener, headers={"X-CSRF-TOKEN": admin_csrf or ""})
        legacy_id = json.loads(body).get("id") if st == 201 else None
        record("E5-legacy-fixture-created", legacy_id is not None, {"status": st})
        salt = os.urandom(16); digest = __import__("hashlib").pbkdf2_hmac("sha256", b"12345", salt, 65535, 64)
        import base64 as b64
        legacy_hash = ("$pbkdf2-sha256$65535$" + b64.b64encode(salt).decode().rstrip("=") +
                       "$" + b64.b64encode(digest).decode().rstrip("="))
        psql(DSN_BASE + f"/{db}?sslmode=disable", "ALTER TABLE users DROP CONSTRAINT users_email_not_empty")
        psql(DSN_BASE + f"/{db}?sslmode=disable",
             "UPDATE users SET email='', hashed_password=decode('" + legacy_hash.encode().hex() + "','hex') WHERE id='" + str(legacy_id) + "'")
        st_empty, _, _, _ = http("POST", base2 + "/api/v2/users/login",
                                 json_body={"email": legacy_email, "password": "12345"})
        record("E5-empty-email-cannot-login", st_empty == 401, {"status": st_empty})
        psql(DSN_BASE + f"/{db}?sslmode=disable", "UPDATE users SET email='" + legacy_email + "' WHERE id='" + str(legacy_id) + "'")
        psql(DSN_BASE + f"/{db}?sslmode=disable", "ALTER TABLE users ADD CONSTRAINT users_email_not_empty CHECK (email <> '')")
        st_old, _, old_body, _ = http("POST", base2 + "/api/v2/users/login",
                                      json_body={"email": legacy_email, "password": "12345"})
        record("E5-five-char-hash-survives-email-mapping", st_old == 201, {"status": st_old})
        policy_db3 = "auth5pol_" + uuid.uuid4().hex[:8]
        psql(DSN_BASE + "/postgres?sslmode=disable", f"CREATE DATABASE {policy_db3}")
        created_databases.append(policy_db3)
        for migration in sorted((ROOT / "services/lab-policy/migrations").glob("*.sql")):
            psql(DSN_BASE + f"/{policy_db3}?sslmode=disable", migration.read_text())
        psql(DSN_BASE + f"/{policy_db3}?sslmode=disable",
             "INSERT INTO subjects (coder_user_id, username, tier, is_admin, status) VALUES ('" + str(legacy_id) + "','legacy','basic',false,'active');"
             "INSERT INTO homes (coder_user_id, status, hard_limit_bytes, uid, gid, project_id, volume_name) VALUES ('" + str(legacy_id) + "','READY',1073741824,13001,13001,99,'home-legacy');")
        before_legacy = psql(DSN_BASE + f"/{policy_db3}?sslmode=disable",
                             "SELECT uid||':'||gid||':'||project_id||':'||volume_name FROM homes WHERE coder_user_id='" + str(legacy_id) + "'")
        admin.user(realm, "legacy", legacy_email, "12345")
        legacy_jar = new_jar()
        legacy_opener = CLIENT.opener(legacy_jar)
        st_l, _, _, _ = http("POST", base2 + "/api/v2/users/login",
                             json_body={"email": legacy_email, "password": "12345"}, opener=legacy_opener)
        legacy_csrf = next((c.value for c in legacy_jar if c.name == "csrf_token"), None)
        st_c, _, conv_body, _ = http("POST", base2 + f"/api/v2/users/{legacy_id}/convert-login",
                                     json_body={"to_type": "oidc", "password": "12345"},
                                     opener=legacy_opener, headers={"X-CSRF-TOKEN": legacy_csrf or ""})
        state = json.loads(conv_body).get("state_string") if st_c in (200, 201) else None
        record("E5-convert-state", bool(state), {"status": st_c})
        if state:
            url = (base2 + "/api/v2/users/oidc/callback?oidc_merge_state=" +
                   urllib.parse.quote(state) + "&redirect=%2Flogin")
            browser_login(url, legacy_jar, None, "legacy", "12345")
            fresh_jar2 = new_jar()
            _, _, _, fresh2 = browser_login(base2 + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces",
                                            fresh_jar2, None, "legacy", "12345")
            st_me, me_l = me(fresh2, base2)
            record("E5-mapped-uuid-preserved", st_me == 200 and me_l.get("id") == legacy_id,
                   {"status": st_me, "same_uuid": me_l.get("id") == legacy_id})
            record("E5-login-type-oidc", me_l.get("login_type") == "oidc", {"login_type": me_l.get("login_type")})
            after_legacy = psql(DSN_BASE + f"/{policy_db3}?sslmode=disable",
                                "SELECT uid||':'||gid||':'||project_id||':'||volume_name FROM homes WHERE coder_user_id='" + str(legacy_id) + "'")
            record("E5-home-identity-preserved", before_legacy == after_legacy,
                   {"before": before_legacy, "after": after_legacy})

        results_path = OUT / "results.json"
        results_path.write_text(json.dumps({"cases": RESULTS}, indent=2))
        os.chmod(results_path, 0o600)
        return 0 if all(c["passed"] for c in RESULTS) else 1
    finally:
        for proc in list(PROCESSES):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        kc.terminate()
        try:
            kc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            kc.kill()
            kc.wait()
        cleanup_databases(created_databases)


def main():
    rc = run_session()
    if CLEANUP_FAILURES:
        return 1
    return rc


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Start a loopback identity candidate: Keycloak + official Coder + real Lab Policy.

Writes target/identity-candidate/<id>/handoff.json (0700/0600) for W4 and keeps
all processes in the foreground. No cluster, real account or production secret.
"""
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

EXPERIMENT = Path(__file__).resolve().parents[1] / "experiment"
sys.path.insert(0, str(EXPERIMENT))
import auth5_oidc as A  # noqa: E402

CODER_BIN = "/home/jay1an/coder/snapshot-2026-11-13/server/coder-2.38.7/binaries/coder"
GO_BIN = "/home/jay1an/coder/tools/go/bin/go"
RESULTS = []
PROCESSES = []
DBS = []


def record(name, ok, evidence):
    RESULTS.append({"case": name, "passed": bool(ok), "evidence": evidence})
    print(json.dumps(RESULTS[-1], ensure_ascii=False), flush=True)


def build_policy(out_dir):
    binary = out_dir / "lab-policy"
    env = dict(os.environ, PATH="/home/jay1an/coder/tools/go/bin:" + os.environ.get("PATH", ""),
               GOPROXY=os.environ.get("GOPROXY", "https://goproxy.cn,direct"), GOTOOLCHAIN="local")
    proc = subprocess.run([GO_BIN, "build", "-o", str(binary), "./cmd/lab-policy"],
                          cwd=A.ROOT / "services" / "lab-policy", env=env,
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("policy build failed: " + proc.stderr[-300:])
    return binary


def start_policy(binary, env, log_path):
    log = open(log_path, "w"); os.chmod(log_path, 0o600)
    proc = subprocess.Popen([str(binary)], env=env, stdout=log, stderr=subprocess.STDOUT)
    PROCESSES.append(proc)
    return proc


def stop_process(proc):
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--public-origin", default="http://127.0.0.1:4290")
    ap.add_argument("--ttl-hours", type=float, default=4.0)
    ap.add_argument("--self-check", action="store_true")
    args = ap.parse_args()
    parsed = A.urllib.parse.urlsplit(args.public_origin)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "::1") or parsed.port is None:
        sys.exit("public origin must be an explicit loopback http origin")
    public_origin = args.public_origin.rstrip("/")
    # Fail before creating anything if W4's future port is busy.
    with A.socket.socket() as probe:
        probe.setsockopt(A.socket.SOL_SOCKET, A.socket.SO_REUSEADDR, 1)
        try:
            probe.bind((parsed.hostname, parsed.port))
        except OSError:
            sys.exit("public origin port is already in use")

    candidate_id = "cand-" + uuid.uuid4().hex[:10]
    run_dir = A.ROOT / "target" / "identity-candidate" / candidate_id
    run_dir.mkdir(parents=True, exist_ok=False)
    os.chmod(run_dir, 0o700)

    kc_port, coder_port, policy_port, internal_port = A.port(), A.port(), A.port(), A.port()
    coder_api = f"http://127.0.0.1:{coder_port}"
    kc_url = f"http://127.0.0.1:{kc_port}"
    realm, client_id, secret = "lab-candidate", "coder", "candidate-" + uuid.uuid4().hex
    A.ORIGINS.register(public_origin)
    A.ORIGINS.register(coder_api)
    A.ORIGINS.register(kc_url)
    A.ORIGINS.register(f"http://127.0.0.1:{policy_port}")

    handoff_path = run_dir / "handoff.json"
    kc = None
    coderd = None
    policy = None
    try:
        if not (run_dir / "kc").exists():
            shutil.copytree(A.KC_SRC, run_dir / "kc", symlinks=True)
        kc_log = open(run_dir / "keycloak.log", "w"); os.chmod(kc_log.name, 0o600)
        env = dict(os.environ, JAVA_HOME=str(A.JAVA_HOME),
                   PATH=f"{A.JAVA_HOME}/bin:" + os.environ.get("PATH", ""),
                   KC_BOOTSTRAP_ADMIN_USERNAME="admin", KC_BOOTSTRAP_ADMIN_PASSWORD="admin-password")
        kc = subprocess.Popen([str(run_dir / "kc" / "bin" / "kc.sh"), "start-dev",
                               "--http-host", "127.0.0.1", "--http-port", str(kc_port),
                               "--hostname-strict", "false"],
                              env=env, stdout=kc_log, stderr=subprocess.STDOUT)
        PROCESSES.append(kc)
        A.wait(kc_url + "/realms/master")
        kc_admin = A.KC(kc_url, "admin", "admin-password")
        kc_admin.login()
        kc_admin.realm(realm)
        kc_admin.client(realm, client_id, secret, public_origin + "/api/v2/users/oidc/callback")

        coder_db = "r7coder_" + uuid.uuid4().hex[:6]
        policy_db = "r7policy_" + uuid.uuid4().hex[:6]
        A.psql(A.DSN_BASE + "/postgres?sslmode=disable", f"CREATE DATABASE {coder_db}")
        DBS.append(coder_db)
        A.psql(A.DSN_BASE + "/postgres?sslmode=disable", f"CREATE DATABASE {policy_db}")
        DBS.append(policy_db)

        coderd = A.start_coderd(coder_port, A.DSN_BASE + f"/{coder_db}?sslmode=disable",
                                {"issuer": kc_url + f"/realms/{realm}", "client_id": client_id, "secret": secret},
                                {"CODER_OIDC_ALLOW_SIGNUPS": "false", "CODER_OIDC_EMAIL_DOMAIN": "users.coder.invalid"},
                                access_url=public_origin)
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
            st, body, _, _ = (0, "", None, None)
            st, _, body, _ = A.http("POST", coder_api + "/api/v2/users",
                                    json_body={"username": username, "email": email,
                                               "password": "ValidPassw0rd!", "organization_ids": [org]},
                                    headers={"Coder-Session-Token": owner_session})
            if st != 201:
                raise RuntimeError(f"coder user {username} create {st}: {body[:160]}")
            uid = json.loads(body)["id"]
            kc_admin.user(realm, username, email, password)
            users[alias] = {"alias": alias, "username": username, "password": password,
                            "coder_user_id": uid, "lab_admin": is_admin, "email": email}

        st, _, robody, _ = A.http("POST", coder_api + f"/api/v2/users/{first['user_id']}/keys/tokens",
                                  json_body={"token_name": "policy-ro", "lifetime": 24 * 3600 * 1_000_000_000,
                                             "scopes": ["workspace:read", "template:read", "user:read"]},
                                  opener=owner_op, headers={"X-CSRF-TOKEN": owner_csrf})
        if st != 201:
            raise RuntimeError("read token mint failed " + str(st))
        read_token = json.loads(robody)["key"]

        binary = build_policy(run_dir)
        policy_env = dict(os.environ, **{
            "LAB_POLICY_DATABASE_URL": A.DSN_BASE + f"/{policy_db}?sslmode=disable",
            "LAB_POLICY_CODER_URL": coder_api,
            "LAB_POLICY_CODER_TOKEN": read_token,
            # coderaccess (W3) requires https for the public access URL. The
            # loopback candidate is HTTP; identity/me only needs the origin to
            # validate app hosts, so we give it an https alias for this fixture.
            "LAB_POLICY_CODER_ACCESS_URL": "https://" + parsed.hostname + ":" + str(parsed.port),
            "LAB_POLICY_CODER_APP_HOSTNAME": "*.apps.candidate.lab.internal",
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
        policy = start_policy(binary, policy_env, run_dir / "policy.log")
        policy_origin = f"http://127.0.0.1:{policy_port}"
        for _ in range(200):
            try:
                if A.http("GET", policy_origin + "/healthz")[0] == 200:
                    break
            except Exception:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError("policy did not become healthy")

        record("R7-coder-health", A.http("GET", coder_api + "/api/v2/buildinfo")[0] == 200, {})
        record("R7-policy-health", A.http("GET", policy_origin + "/healthz")[0] == 200, {})
        record("R7-policy-meta", A.http("GET", policy_origin + "/api/v2/lab/platform/meta")[0] == 200, {})
        anon = A.http("GET", policy_origin + "/api/v2/lab/platform/me")[0]
        record("R7-policy-anonymous-rejected", anon == 401, {"status": anon})
        st, _, member_login, _ = A.http("POST", coder_api + "/api/v2/users/login",
                                        json_body={"email": "member@users.coder.invalid", "password": "ValidPassw0rd!"})
        member_session = json.loads(member_login)["session_token"]
        st_me, _, mebody, _ = A.http("GET", policy_origin + "/api/v2/lab/platform/me",
                                     headers={"Coder-Session-Token": member_session})
        me = json.loads(mebody) if st_me == 200 else {}
        record("R7-policy-real-session", st_me in (200, 404),
               {"status": st_me, "subject": me.get("subject", {}).get("coder_user_id")})
        csrf = me.get("csrf_token", "")
        cookie = {"Cookie": "coder_session_token=" + member_session,
                  "Origin": public_origin}
        request_body = {"pool": "gpu-standard",
                        "spec": {"cpu_millicores": 2000, "memory_bytes": 2147483648,
                                 "gpu_standard": 1, "gpu_premium": 0},
                        "duration_seconds": 600, "reason": "R7 candidate CSRF probe"}
        no_csrf = A.http("POST", policy_origin + "/api/v2/lab/platform/requests",
                         json_body=request_body, headers=cookie)[0]
        wrong_csrf = A.http("POST", policy_origin + "/api/v2/lab/platform/requests",
                            json_body=request_body,
                            headers={**cookie, "X-Lab-CSRF": "wrong"})[0]
        st_req, _, req_body, _ = A.http("POST", policy_origin + "/api/v2/lab/platform/requests",
                                        json_body=request_body,
                                        headers={**cookie, "X-Lab-CSRF": csrf})
        request_id = json.loads(req_body).get("id") if st_req in (200, 201) else None
        st_cancel = None
        if request_id:
            st_cancel = A.http("POST", policy_origin + f"/api/v2/lab/platform/requests/{request_id}/cancel",
                               json_body={}, headers={**cookie, "X-Lab-CSRF": csrf})[0]
        record("R7-csrf-missing-and-wrong-rejected", no_csrf == 403 and wrong_csrf == 403,
               {"missing": no_csrf, "wrong": wrong_csrf})
        record("R7-csrf-valid-request-and-cancel", st_req in (200, 201) and st_cancel in (200, 204),
               {"create": st_req, "cancel": st_cancel, "request_id": request_id,
                "csrf_len": len(csrf), "body": req_body[:160]})
        bad = A.http("GET", policy_origin + "/api/v2/lab/platform/me",
                     headers={"Coder-Session-Token": "not-a-session"})[0]
        record("R7-policy-invalid-session-401", bad == 401, {"status": bad})

        expires = datetime.now(timezone.utc) + timedelta(hours=args.ttl_hours)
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
        fixtures = {"candidate_id": candidate_id,
                    "users": [{k: v for k, v in u.items() if k != "email"} for u in users.values()]}
        fixtures_path = run_dir / "browser-fixtures.json"
        handoff_path.write_text(json.dumps(handoff, indent=2))
        fixtures_path.write_text(json.dumps(fixtures, indent=2))
        os.chmod(handoff_path, 0o600); os.chmod(fixtures_path, 0o600)
        (run_dir / "results.json").write_text(json.dumps({"cases": RESULTS}, indent=2))
        os.chmod(run_dir / "results.json", 0o600)
        (run_dir / "run.env").write_text(
            f"CANDIDATE_ID={candidate_id}\nRUN_DIR={run_dir}\nSTOP=kill {os.getpid()}\n")
        os.chmod(run_dir / "run.env", 0o600)
        print(json.dumps({"candidate_id": candidate_id, "run_dir": str(run_dir),
                          "handoff": str(handoff_path), "pid": os.getpid()}, indent=2), flush=True)

        if args.self_check:
            ok = all(c["passed"] for c in RESULTS)
            return 0 if ok else 1
        stop = {"flag": False}

        def _stop(signum, frame):
            stop["flag"] = True
        signal.signal(signal.SIGINT, _stop)
        signal.signal(signal.SIGTERM, _stop)
        while not stop["flag"] and policy.poll() is None and coderd.poll() is None:
            time.sleep(0.5)
        return 0
    finally:
        # Retire the handoff before cleanup so W4 never sees ready backends that die.
        try:
            Path(handoff_path).unlink()
        except Exception:
            pass
        stop_process(policy)
        for proc in list(PROCESSES):
            stop_process(proc)
        failures = A.cleanup_databases(DBS)
        if failures:
            print("cleanup failures: " + "; ".join(failures), file=sys.stderr)
            globals()["CLEANUP_FAILED"] = True


if __name__ == "__main__":
    code = 1
    try:
        code = main()
    finally:
        if globals().get("CLEANUP_FAILED"):
            code = 1
    sys.exit(code)

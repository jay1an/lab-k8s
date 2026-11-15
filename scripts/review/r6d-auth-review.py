#!/usr/bin/env python3
"""Review the submitted AUTH5 protocol experiment without changing its source.

Additional observations are separate from worker assertions. Only unique local
test databases/processes created by this invocation are cleaned up.
"""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import urllib.parse
from unittest import mock
import uuid

ROOT = Path(__file__).resolve().parents[2]
PG = "/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin/psql"
LIB = "/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu"


def startup_cleanup_probe(worker, out, kill_path=False):
    class SyntheticChild:
        terminated = False
        killed = False
        waited_after_kill = False

        def terminate(self):
            self.terminated = True

        def kill(self):
            self.terminated = True
            self.killed = True

        def wait(self, **kwargs):
            if kill_path and not self.killed:
                raise subprocess.TimeoutExpired("synthetic child", 10)
            self.waited_after_kill = self.killed
            return 0

    child = SyntheticChild()
    with mock.patch.object(worker.subprocess, "Popen", return_value=child), \
            mock.patch.object(worker, "wait", side_effect=RuntimeError("synthetic startup timeout")):
        try:
            worker.start_coderd(12400, "postgres://synthetic", {
                "issuer": "http://127.0.0.1:12401", "client_id": "synthetic", "secret": "synthetic"})
        except RuntimeError:
            pass
    result = {"case": "startup-kill-is-followed-by-wait" if kill_path else "startup-timeout-terminates-spawned-child", "passed": child.terminated and (not kill_path or child.waited_after_kill),
              "real_processes_started": 0, "product_source_changed": False}
    (out / "startup-review.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker-script", type=Path, default=ROOT / "services/lab-policy/scripts/experiment/auth5_oidc.py")
    parser.add_argument("--startup-only", action="store_true", help="Fault injection with no actual child process or database")
    parser.add_argument("--matrix-probes", action="store_true", help="Independently validate current E1 actions and all recorded identities")
    parser.add_argument("--startup-kill-path", action="store_true")
    parser.add_argument("--guard-only", action="store_true", help="Call URL guard only; never open a URL")
    parser.add_argument("--correct-idp-logout", action="store_true", help="Diagnostic: change DELETE user/sessions to POST user/logout in this test process only")
    args = parser.parse_args()
    out = ROOT / "target/review-round6-auth-finish" / ("auth5-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    spec = importlib.util.spec_from_file_location("submitted_auth5", args.worker_script.resolve())
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    worker.ROOT, worker.OUT = ROOT, out
    worker.DSN_BASE = "postgres://labpolicy@127.0.0.1:55432"
    if args.startup_only:
        return startup_cleanup_probe(worker, out, args.startup_kill_path)
    if args.guard_only:
        rows = []
        for name, url in [("refuses-external-host", "https://example.invalid/"),
                          ("refuses-unregistered-loopback-origin", "http://127.0.0.1:1/synthetic-test"),
                          ("refuses-file-scheme", "file://127.0.0.1/synthetic-test")]:
            refused = False
            try:
                worker.guard(url)
            except Exception:
                refused = True
            rows.append({"case": name, "passed": refused})
        result = {"cases": rows, "network_requests": 0, "product_source_changed": False}
        (out / "guard-review.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
        return 0 if all(row["passed"] for row in rows) else 1
    os.environ["JAVA_OPTS_KC_HEAP"] = "-Xms128m -Xmx768m"
    created, processes, observations = set(), [], []
    state = {"users": {}, "disabled": set()}
    matrix_actions, matrix_rows = [], []
    original_run, original_popen = subprocess.run, subprocess.Popen
    original_record, original_me = worker.record, worker.me
    original_start, original_browser = worker.start_coderd, worker.browser_login
    original_user, original_reset, original_disable = worker.KC.user, worker.KC.reset, worker.KC.disable
    original_call, original_http = worker.KC.call, worker.http

    def observe(name, passed, evidence):
        observations.append({"case": name, "passed": bool(passed), "evidence": evidence})

    def run_capture(argv, *rest, **kwargs):
        result = original_run(argv, *rest, **kwargs)
        if isinstance(argv, list) and str(argv[0]) == PG and "-c" in argv and result.returncode == 0:
            match = re.fullmatch(r"CREATE DATABASE (auth5(?:pol)?_[0-9a-f]{8})", argv[argv.index("-c") + 1])
            if match:
                created.add(match.group(1))
        return result

    def popen_capture(argv, *rest, **kwargs):
        if args.matrix_probes and isinstance(argv, list) and str(argv[0]) == str(worker.CODER_BIN):
            config = out / ("coder-" + str(len(processes)))
            argv = [argv[0], "--global-config", str(config)] + argv[1:]
            kwargs["env"] = dict(kwargs.get("env", os.environ), CODER_CACHE_DIRECTORY=str(config / "cache"))
        proc = original_popen(argv, *rest, **kwargs)
        if isinstance(argv, list) and (str(argv[0]) == str(worker.CODER_BIN) or str(argv[0]).endswith("/kc/bin/kc.sh")):
            processes.append(proc)
        return proc

    def start_capture(port, dsn, oidc, *rest, **kwargs):
        state["base"] = f"http://127.0.0.1:{port}"
        return original_start(port, dsn, oidc, *rest, **kwargs)

    def snapshot():
        values = {}
        for name, opener in [("a_cookie", state.get("alice_opener")), ("b_cookie", state.get("bob_opener"))]:
            if opener:
                status, user = original_me(opener, state["base"])
                values[name] = [status, user.get("id")]
        for name in ("a_token", "b_token"):
            if state.get(name):
                status, _, body, _ = original_http("GET", state["base"] + "/api/v2/users/me", token=state[name])
                values[name] = [status, json.loads(body).get("id") if status == 200 else None]
        return values

    def call_capture(admin, method, path, body=None):
        kind = None
        if path.endswith("/reset-password"):
            kind = "idp-password-reset"
        elif method == "PUT" and isinstance(body, dict) and body.get("enabled") is False:
            kind = "idp-disable"
        elif path.endswith("/sessions") and method == "DELETE":
            kind = "idp-session-logout"
        elif path.endswith("/logout") and method == "POST":
            kind = "idp-session-logout"
        before = snapshot() if args.matrix_probes and kind and state.get("matrix_started") else None
        if args.correct_idp_logout and method == "DELETE" and path.endswith("/sessions"):
            method, path = "POST", path[:-len("/sessions")] + "/logout"
        result = original_call(admin, method, path, body)
        if method == "PUT" and isinstance(body, dict) and body.get("enabled") is True and 200 <= result[0] < 300:
            state["disabled"].discard(state["users"].get(str(body.get("id") or path.rsplit("/", 1)[-1])))
        if args.matrix_probes and kind:
            matrix_actions.append({"kind": kind, "method": method, "status": result[0], "before": before})
        return result

    def http_capture(method, url, *rest, **kwargs):
        path = urllib.parse.urlsplit(url).path
        is_coder = state.get("base") and url.startswith(state["base"] + "/api/v2/")
        kind = None
        if is_coder and method == "POST" and path.endswith("/users/logout"):
            kind = "coder-logout"
        elif is_coder and method == "PUT" and path.endswith("/status/suspend"):
            kind = "coder-suspend"
        elif is_coder and method == "DELETE" and "/keys/" in path:
            kind = "delete-api-key"
        before = snapshot() if args.matrix_probes and kind and state.get("matrix_started") else None
        result = original_http(method, url, *rest, **kwargs)
        request_body = kwargs.get("json_body") or {}
        if args.matrix_probes and is_coder and method == "POST" and path.endswith("/keys/tokens") and result[0] == 201:
            name = {"revoke-a": "a_token", "control-b": "b_token"}.get(request_body.get("token_name"))
            if name:
                state[name] = json.loads(result[2])["key"]
        if args.matrix_probes and kind:
            matrix_actions.append({"kind": kind, "method": method, "status": result[0], "before": before})
        return result

    def user_capture(admin, realm, username, email, password, verified=True):
        user = original_user(admin, realm, username, email, password, verified)
        state["admin"], state["realm"] = admin, realm
        state["users"][user["id"]] = username
        return user

    def reset_capture(admin, realm, user_id, password):
        result = original_reset(admin, realm, user_id, password)
        state["reset_actor"] = state["users"].get(user_id)
        return result

    def disable_capture(admin, realm, user_id):
        result = original_disable(admin, realm, user_id)
        if result in (200, 204):
            state["disabled"].add(state["users"].get(user_id))
        return result

    def me_capture(opener, base):
        result = original_me(opener, base)
        state["last_me"] = result
        return result

    def browser_capture(url, jar, page=None, username="alice", password="Ab3!x"):
        result = original_browser(url, jar, page, username, password)
        if args.matrix_probes:
            state[username + "_opener"] = result[3]
            state[username + "_final"] = {"status": result[0], "path": urllib.parse.urlsplit(result[1]).path}
        redirect = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)).get("redirect", "")
        if redirect.startswith("https://evil.example"):
            status, user = original_me(result[3], state["base"])
            observe("external-redirect-probe-authenticates-target-user", status == 200 and user.get("username") == username,
                    {"username": username, "disabled_in_idp": username in state["disabled"],
                     "me_status": status, "me_username": user.get("username"), "login_status": result[0]})
        return result

    def record_capture(name, passed, evidence):
        original_record(name, passed, evidence)
        if args.matrix_probes and name in ("E1-baseline-both-sessions", "E1-baseline-all-four-credentials"):
            state["matrix_started"] = True
            state["a_id"], state["b_id"] = evidence["a_cookie"][1], evidence["b_cookie"][1]
            state["four_credentials"] = name == "E1-baseline-all-four-credentials"
        mapping = {
            "E1-idp-password-reset-keeps-coder-session": ("idp-password-reset", 200, 200),
            "E1-idp-disable-keeps-coder-session": ("idp-disable", 200, 200),
            "E1-idp-session-logout-keeps-coder-session": ("idp-session-logout", 200, 200),
            "E1-idp-logout-keeps-coder-session": ("idp-session-logout", 200, 200),
            "E1-coder-logout-invalidates-cookie": ("coder-logout", 401, 200),
            "E1-admin-suspend": ("coder-suspend", 401, 401),
            "E1-delete-api-key-revokes-token-only": ("delete-api-key", 200, 401),
        }
        if args.matrix_probes and name in mapping:
            kind, cookie_expected, token_expected = mapping[name]
            action = next((row for row in reversed(matrix_actions) if row["kind"] == kind), {})
            after = snapshot()
            before = action.get("before") or {}
            pre_valid = before.get("a_cookie") == [200, state["a_id"]] and before.get("a_token") == [200, state["a_id"]] and before.get("b_cookie") == [200, state["b_id"]]
            post_valid = after.get("a_cookie") == [cookie_expected, state["a_id"] if cookie_expected == 200 else None] and after.get("a_token") == [token_expected, state["a_id"] if token_expected == 200 else None] and after.get("b_cookie") == [200, state["b_id"]]
            if state.get("four_credentials"):
                pre_valid = pre_valid and before.get("b_token") == [200, state["b_id"]]
                post_valid = post_valid and after.get("b_token") == [200, state["b_id"]]
            action_ok = 200 <= action.get("status", 0) < 300
            matrix_rows.append({"action": kind, "action_http_status": action.get("status"), "before": before, "after": after,
                                "preconditions_valid": pre_valid, "postconditions_valid": post_valid, "operation_succeeded": action_ok})
            observe("matrix-" + kind, pre_valid and post_valid and action_ok, {"operation_succeeded": action_ok, "before_valid": pre_valid, "after_valid": post_valid})
        if args.matrix_probes and name == "E2-bound-account-still-logs-in":
            status, user = original_me(state["bob_opener"], state["base"])
            observe("bound-identity-preserves-existing-uuid", status == 200 and user.get("id") == state["b_id"], {"same_uuid": user.get("id") == state["b_id"]})
        if args.matrix_probes and name == "E2-unknown-allowed-domain-rejected":
            final = state.get("qa-unbound_final", {})
            # http() reports its starting URL for HTTPError. That URL cannot
            # identify the final failing endpoint after implicit redirects.
            status, user = original_me(state["qa-unbound_opener"], state["base"])
            observe("unknown-signup-disabled-leaves-no-user", final.get("status") == 403 and status == 401 and not user.get("id") and evidence.get("users_before") == evidence.get("users_after"),
                    {"flow_status": final.get("status"), "me_status": status, "user_count_unchanged": evidence.get("users_before") == evidence.get("users_after")})
        if name == "idp-password-reset-does-not-revoke-existing-coder-session":
            status, user = state["last_me"]
            actor = state.get("reset_actor")
            observe("password-reset-probe-checks-reset-users-session", status == 200 and user.get("username") == actor,
                    {"reset_username": actor, "checked_username": user.get("username"), "status": status})
        if name == "unknown-email-domain-is-rejected":
            # This is a separate negative acceptance probe. A forbidden domain
            # does not demonstrate denial of unknown identities in allowed domains.
            admin, realm = state["admin"], state["realm"]
            original_user(admin, realm, "qa-unbound", "qa-unbound@users.coder.invalid", "12345")
            jar = worker.httpcookie.CookieJar()
            result = original_browser(state["base"] + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces", jar, None, "qa-unbound", "12345")
            status, user = original_me(result[3], state["base"])
            observe("unknown-subject-in-allowed-domain-is-denied", status != 200 and not user.get("id"),
                    {"login_status": result[0], "me_status": status, "created_username": user.get("username")})

    worker.start_coderd, worker.browser_login = start_capture, browser_capture
    worker.KC.user, worker.KC.reset, worker.KC.disable = user_capture, reset_capture, disable_capture
    worker.record, worker.me = record_capture, me_capture
    if args.matrix_probes:
        worker.KC.call, worker.http = call_capture, http_capture
    code, error = None, None
    log_path = out / "private-run.log"
    with os.fdopen(os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as log:
        try:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log), \
                    mock.patch.object(subprocess, "run", side_effect=run_capture), \
                    mock.patch.object(subprocess, "Popen", side_effect=popen_capture):
                code = worker.main()
        except Exception as exc:
            error = type(exc).__name__
        finally:
            for proc in processes:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)
            for db in sorted(created):
                original_run([PG, "postgres://labpolicy@127.0.0.1:55432/postgres?sslmode=disable", "-v", "ON_ERROR_STOP=1", "-c",
                              "DROP DATABASE IF EXISTS " + db + " WITH (FORCE)"], capture_output=True,
                             env=dict(os.environ, LD_LIBRARY_PATH=LIB), check=True)
            if (out / "kc").is_dir():
                shutil.rmtree(out / "kc")
    cases = [{"case": r["case"], "passed": r["passed"]} for r in worker.RESULTS]
    result = {"worker_exit": code, "error_type": error, "worker_passed": sum(r["passed"] for r in cases),
              "worker_failed": sum(not r["passed"] for r in cases), "worker_cases": cases,
              "observations": observations, "cleanup_databases": len(created), "out": str(out), "product_source_changed": False}
    result["worker_source_sha256"] = hashlib.sha256(args.worker_script.read_bytes()).hexdigest()
    result["diagnostic_idp_logout"] = args.correct_idp_logout
    if args.matrix_probes:
        result["matrix_rows"] = matrix_rows
    (out / "review.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("worker_cases", "matrix_rows")}, indent=2))
    if args.matrix_probes:
        print(json.dumps({"matrix": [{k: row[k] for k in ("action", "action_http_status", "preconditions_valid", "postconditions_valid", "operation_succeeded")} for row in matrix_rows]}))
    return 0 if code == 0 and error is None and all(r["passed"] for r in observations) else 1


if __name__ == "__main__":
    raise SystemExit(main())

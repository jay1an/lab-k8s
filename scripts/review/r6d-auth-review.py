#!/usr/bin/env python3
"""Review the submitted AUTH5 protocol experiment without changing its source.

Additional observations are separate from worker assertions. Only unique local
test databases/processes created by this invocation are cleaned up.
"""
import argparse
import contextlib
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


def startup_cleanup_probe(worker, out):
    class SyntheticChild:
        terminated = False

        def terminate(self):
            self.terminated = True

        def kill(self):
            self.terminated = True

        def wait(self, **kwargs):
            return 0

    child = SyntheticChild()
    with mock.patch.object(worker.subprocess, "Popen", return_value=child), \
            mock.patch.object(worker, "wait", side_effect=RuntimeError("synthetic startup timeout")):
        try:
            worker.start_coderd(12400, "postgres://synthetic", {
                "issuer": "http://127.0.0.1:12401", "client_id": "synthetic", "secret": "synthetic"})
        except RuntimeError:
            pass
    result = {"case": "startup-timeout-terminates-spawned-child", "passed": child.terminated,
              "real_processes_started": 0, "product_source_changed": False}
    (out / "startup-review.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker-script", type=Path, default=ROOT / "services/lab-policy/scripts/experiment/auth5_oidc.py")
    parser.add_argument("--startup-only", action="store_true", help="Fault injection with no actual child process or database")
    args = parser.parse_args()
    out = ROOT / "target/review-round6-auth-finish" / ("auth5-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    spec = importlib.util.spec_from_file_location("submitted_auth5", args.worker_script.resolve())
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    worker.ROOT, worker.OUT = ROOT, out
    worker.DSN_BASE = "postgres://labpolicy@127.0.0.1:55432"
    if args.startup_only:
        return startup_cleanup_probe(worker, out)
    os.environ["JAVA_OPTS_KC_HEAP"] = "-Xms128m -Xmx768m"
    created, processes, observations = set(), [], []
    state = {"users": {}, "disabled": set()}
    original_run, original_popen = subprocess.run, subprocess.Popen
    original_record, original_me = worker.record, worker.me
    original_start, original_browser = worker.start_coderd, worker.browser_login
    original_user, original_reset, original_disable = worker.KC.user, worker.KC.reset, worker.KC.disable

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
        proc = original_popen(argv, *rest, **kwargs)
        if isinstance(argv, list) and (str(argv[0]) == str(worker.CODER_BIN) or str(argv[0]).endswith("/kc/bin/kc.sh")):
            processes.append(proc)
        return proc

    def start_capture(port, dsn, oidc):
        state["base"] = f"http://127.0.0.1:{port}"
        return original_start(port, dsn, oidc)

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
        redirect = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)).get("redirect", "")
        if redirect.startswith("https://evil.example"):
            status, user = original_me(result[3], state["base"])
            observe("external-redirect-probe-authenticates-target-user", status == 200 and user.get("username") == username,
                    {"username": username, "disabled_in_idp": username in state["disabled"],
                     "me_status": status, "me_username": user.get("username"), "login_status": result[0]})
        return result

    def record_capture(name, passed, evidence):
        original_record(name, passed, evidence)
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
    (out / "review.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if code == 0 and error is None and all(r["passed"] for r in observations) else 1


if __name__ == "__main__":
    raise SystemExit(main())

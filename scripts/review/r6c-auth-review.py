#!/usr/bin/env python3
"""Review worker AUTH5 on fresh local services; optional protocol diagnostic.

The diagnostic changes only the outgoing conversion query parameter in this
test process, not worker/product source. Its result is reported separately from
the original submitted script. All credentials are synthetic; logs stay ignored.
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--correct-conversion-parameter", action="store_true")
    args = parser.parse_args()
    mode = "diagnostic" if args.correct_conversion_parameter else "submitted"
    out = ROOT / "target/review-round6-closeout" / ("auth5-" + mode + "-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True)
    spec = importlib.util.spec_from_file_location("worker_auth5", ROOT / "services/lab-policy/scripts/experiment/auth5_oidc.py")
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    worker.ROOT, worker.OUT = ROOT, out
    worker.DSN_BASE = "postgres://labpolicy@127.0.0.1:55432"
    os.environ["JAVA_OPTS_KC_HEAP"] = "-Xms128m -Xmx768m"
    created, processes, state = set(), [], {}
    original_run, original_popen = subprocess.run, subprocess.Popen
    original_http, original_record, original_start = worker.http, worker.record, worker.start_coderd

    def run_capture(argv, *rest, **kwargs):
        result = original_run(argv, *rest, **kwargs)
        if isinstance(argv, list) and str(argv[0]) == PG and "-c" in argv and result.returncode == 0:
            sql = argv[argv.index("-c") + 1]
            found = re.fullmatch(r"CREATE DATABASE (auth5(?:pol)?_[0-9a-f]{8})", sql)
            if found:
                created.add(found.group(1))
        return result

    def popen_capture(argv, *rest, **kwargs):
        proc = original_popen(argv, *rest, **kwargs)
        if isinstance(argv, list) and (str(argv[0]) == str(worker.CODER_BIN) or str(argv[0]).endswith("/kc/bin/kc.sh")):
            processes.append(proc)
        return proc

    def start_capture(port, dsn, oidc):
        state["base"] = f"http://127.0.0.1:{port}"
        return original_start(port, dsn, oidc)

    def http_capture(method, url, *rest, **kwargs):
        u = urllib.parse.urlsplit(url)
        query = dict(urllib.parse.parse_qsl(u.query))
        if args.correct_conversion_parameter and method == "GET" and u.path == "/api/v2/users/oidc/callback" and query.get("state", "").startswith("convert-") and "code" not in query:
            query["oidc_merge_state"] = query.pop("state")
            url = urllib.parse.urlunsplit(u._replace(query=urllib.parse.urlencode(query)))
        return original_http(method, url, *rest, **kwargs)

    def record_capture(name, ok, evidence):
        original_record(name, ok, evidence)
        if name == "convert-login-keeps-same-uuid":
            state["bob_id"] = evidence.get("before")
        if args.correct_conversion_parameter and name == "convert-login-switches-to-oidc":
            # Conversion can invalidate the old password session. Check the real
            # database, then establish a NEW IdP/Coder session instead of treating
            # that old cookie as proof of success or failure.
            db = next(db for db in created if db.startswith("auth5_"))
            user_id = str(uuid.UUID(state["bob_id"]))
            query = original_run([PG, "postgres://labpolicy@127.0.0.1:55432/" + db + "?sslmode=disable", "-tAc",
                                  "SELECT login_type FROM users WHERE id='" + user_id + "'"], capture_output=True, text=True,
                                 env=dict(os.environ, LD_LIBRARY_PATH=LIB), check=True)
            original_record("diagnostic-persisted-login-type-is-oidc", query.stdout.strip() == "oidc",
                            {"login_type": query.stdout.strip()})
            jar = worker.httpcookie.CookieJar()
            _, _, _, opener = worker.browser_login(state["base"] + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces", jar, username="bob", password="Ab3!x")
            status, user = worker.me(opener, state["base"])
            original_record("diagnostic-fresh-oidc-cookie-same-user", status == 200 and user.get("id") == state.get("bob_id") and user.get("login_type") == "oidc",
                            {"status": status, "same_uuid": user.get("id") == state.get("bob_id"), "login_type": user.get("login_type")})

    worker.http, worker.record, worker.start_coderd = http_capture, record_capture, start_capture
    code = None
    error = None
    with open(out / "private-run.log", "w") as log:
        os.chmod(log.name, 0o600)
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
                original_run([PG, "postgres://labpolicy@127.0.0.1:55432/postgres?sslmode=disable", "-v", "ON_ERROR_STOP=1", "-c", "DROP DATABASE IF EXISTS " + db + " WITH (FORCE)"],
                             capture_output=True, env=dict(os.environ, LD_LIBRARY_PATH=LIB), check=True)
            if (out / "kc").is_dir():
                shutil.rmtree(out / "kc")
    rows = [{"case": row["case"], "passed": row["passed"]} for row in worker.RESULTS]
    result = {"mode": mode, "exit": code, "error_type": error, "passed": sum(row["passed"] for row in rows),
              "failed": sum(not row["passed"] for row in rows), "cases": rows,
              "out": str(out), "cleanup_databases": len(created), "product_source_changed": False}
    (out / "review.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if code == 0 and error is None else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Reproduce the workspace probe's polling error; optionally diagnose its URL.

Only the outgoing job-status URL changes in diagnostic mode. The submitted
worker source is not edited. The official Coder and Terraform run on loopback
with synthetic PostgreSQL data and no Kubernetes or external resource.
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
import sys
import time
from unittest import mock
import uuid

ROOT = Path(__file__).resolve().parents[2]
PG = "/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin/psql"
LIB = "/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker-script", type=Path, default=ROOT / "services/lab-policy/scripts/experiment/auth5_workspace.py")
    parser.add_argument("--diagnostic-path", action="store_true")
    args = parser.parse_args()
    source = args.worker_script.resolve()
    mode = "diagnostic" if args.diagnostic_path else "submitted"
    out = ROOT / "target/review-round6-evidence" / (mode + "-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    os.umask(0o077)
    sys.path.insert(0, str(source.parent))
    spec = importlib.util.spec_from_file_location("workspace_submitted", source)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    worker.OUT = worker.base.OUT = out
    worker.base.DSN_BASE = "postgres://labpolicy@127.0.0.1:55432"
    state, polls, created, processes = {}, [], set(), []
    original_api, original_wait = worker.api, worker.wait_job
    original_first = worker.base.first_user
    original_run, original_popen = subprocess.run, subprocess.Popen

    def run_capture(argv, *rest, **kwargs):
        result = original_run(argv, *rest, **kwargs)
        if isinstance(argv, list) and str(argv[0]) == PG and "-c" in argv and result.returncode == 0:
            match = re.fullmatch(r"CREATE DATABASE (auth5ws_[0-9a-f]{8})", argv[argv.index("-c") + 1])
            if match:
                created.add(match.group(1))
        return result

    def popen_capture(argv, *rest, **kwargs):
        is_coder = isinstance(argv, list) and str(argv[0]) == str(worker.base.CODER_BIN)
        if is_coder:
            argv = [argv[0], "--global-config", str(out / "config")] + argv[1:]
            kwargs["env"] = dict(kwargs.get("env", os.environ), CODER_CACHE_DIRECTORY=str(out / "cache"))
        proc = original_popen(argv, *rest, **kwargs)
        if is_coder:
            processes.append(proc)
        return proc

    def first_capture(*a, **kw):
        result = original_first(*a, **kw)
        state["first"] = result[1]
        return result

    def api_capture(method, path, body=None, token=None, raw=None, ctype=None):
        requested_path = path
        if method == "POST" and path.endswith("/templateversions"):
            state["org"] = path.split("/")[4]
        if method == "GET" and path.startswith("/api/v2/provisionerjobs/") and args.diagnostic_path:
            path = "/api/v2/organizations/" + state["org"] + "/provisionerjobs/" + path.rsplit("/", 1)[1]
        status, response = original_api(method, path, body, token, raw, ctype)
        if method == "GET" and requested_path.startswith("/api/v2/provisionerjobs/"):
            polls.append({"requested_path": requested_path, "actual_path": path, "http_status": status})
        if method == "POST" and path.endswith("/workspaces") and status == 201:
            state["workspace_created"] = json.loads(response)
        if method == "GET" and "/workspace/" in path and status == 200:
            state["workspace_read"] = json.loads(response)
        if method == "GET" and path.endswith("/parameters") and status == 200:
            state["parameters"] = json.loads(response)
        return status, response

    def wait_capture(token, job_id, seconds=120):
        try:
            # The original URL returns 404 every time: two seconds reproduces
            # the same condition without another pointless two-minute wait.
            return original_wait(token, job_id, seconds=seconds if args.diagnostic_path else 2)
        except RuntimeError:
            if not args.diagnostic_path and state.get("org"):
                for _ in range(40):
                    status, text = original_api("GET", "/api/v2/organizations/" + state["org"] + "/provisionerjobs/" + job_id, token=token)
                    job = json.loads(text) if status == 200 else {}
                    state["correct_endpoint_probe"] = {"http_status": status, "job_status": job.get("status")}
                    if status != 200 or job.get("status") in ("succeeded", "failed", "canceled"):
                        break
                    time.sleep(0.25)
            raise

    worker.api, worker.wait_job, worker.base.first_user = api_capture, wait_capture, first_capture
    code, error = None, None
    with open(out / "private-run.log", "w") as log:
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
            if (out / "cache").is_dir():
                shutil.rmtree(out / "cache")
    cases = [{"case": r["case"], "passed": r["passed"]} for r in worker.base.RESULTS]
    extra = []
    if args.diagnostic_path:
        read, made = state.get("workspace_read", {}), state.get("workspace_created", {})
        extra.append({"case": "actual-workspace-id-and-owner", "passed": bool(read.get("id")) and read.get("id") == made.get("id") and read.get("owner_id") == state.get("first", {}).get("user_id")})
        params = {r["name"]: r["value"] for r in state.get("parameters", [])}
        extra.append({"case": "actual-nonempty-build-parameters", "passed": params.get("cpu") == "4"})
    result = {"mode": mode, "worker_source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
              "worker_exit": code, "error_type": error, "worker_cases": cases,
              "worker_passed": sum(r["passed"] for r in cases), "worker_failed": sum(not r["passed"] for r in cases),
              "polls": polls, "correct_endpoint_probe": state.get("correct_endpoint_probe"), "observations": extra,
              "cleanup_databases": len(created), "product_source_changed": False, "out": str(out)}
    (out / "review.json").write_text(json.dumps(result, indent=2) + "\n")
    # A summary, never the API response carrying a credential.
    print(json.dumps({k: v for k, v in result.items() if k != "polls"}, indent=2))
    print(json.dumps({"poll_count": len(polls), "poll_http_statuses": sorted(set(r["http_status"] for r in polls))}))
    return 0 if code == 0 and error is None and all(r["passed"] for r in extra) else 1


if __name__ == "__main__":
    raise SystemExit(main())

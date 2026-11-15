#!/usr/bin/env python3
"""Run the submitted E6 suite and independently inspect its own real children.

The bootstrap only places child output in this invocation's private directory.
It does not supply lifecycle handling, Coder config/cache flags or cleanup.
"""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import uuid
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker-test", type=Path, default=ROOT / "services/lab-policy/scripts/experiment/auth5_cleanup_test.py")
    args = parser.parse_args()
    source = args.worker_test.resolve()
    out = ROOT / "target/review-round6-auth-finish" / ("e6-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    sys.path.insert(0, str(source.parent))
    spec = importlib.util.spec_from_file_location("submitted_cleanup_suite", source)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    worker.A.OUT = out / "parent"
    worker.A.OUT.mkdir(mode=0o700)
    worker.A.DSN_BASE = "postgres://labpolicy@127.0.0.1:55432"
    children = []
    original_popen = subprocess.Popen
    ctrl_observations = []

    def popen_capture(argv, *rest, **kwargs):
        if isinstance(argv, list) and len(argv) > 1 and Path(str(argv[1])).name == "auth5_oidc.py":
            child_out = out / ("child-" + uuid.uuid4().hex[:8])
            child_source = Path(argv[1]).resolve()
            env = dict(kwargs.get("env", os.environ), JAVA_OPTS_KC_HEAP="-Xms128m -Xmx768m",
                       PG_DSN_BASE="postgres://labpolicy@127.0.0.1:55432")
            is_ctrl = bool(env.get("AUTH5_READY_FILE"))
            ready = Path(env.get("AUTH5_READY_FILE") or (child_out / "ready.json"))
            env["AUTH5_READY_FILE"] = str(ready)
            bootstrap = ("import importlib.util,sys; "
                + "s=importlib.util.spec_from_file_location('auth5_child'," + repr(str(child_source)) + "); "
                + "a=importlib.util.module_from_spec(s);s.loader.exec_module(a); "
                + "a.ROOT=a.Path(" + repr(str(ROOT)) + ");a.OUT=a.Path(" + repr(str(child_out)) + "); "
                + "sys.exit(a.main())")
            kwargs["env"] = env
            proc = original_popen([sys.executable, "-c", bootstrap], *rest, **kwargs)
            original_send = proc.send_signal

            def send_checked(value):
                if value == signal.SIGINT:
                    info = json.loads(ready.read_text()) if ready.exists() else {}
                    db = info.get("db", "")
                    present = worker.A.psql(worker.A.DSN_BASE + "/postgres?sslmode=disable",
                        "SELECT EXISTS (SELECT 1 FROM pg_database WHERE datname='" + db + "')") == "t" if re.fullmatch(r"auth5_[0-9a-f]{8}", db) else False
                    ctrl_observations.append({"case": "sigint-target-has-live-owned-services", "passed": proc.poll() is None and info.get("pid") == proc.pid and present and alive(info["coder_pid"]) and alive(info["kc_pid"]),
                                              "parent_live": proc.poll() is None, "owned_db_exists": present})
                return original_send(value)

            proc.send_signal = send_checked
            children.append({"proc": proc, "ready": ready, "out": child_out, "kind": "ctrl-c" if is_ctrl else "normal"})
            return proc
        return original_popen(argv, *rest, **kwargs)

    code, error = None, None
    log_path = out / "private-run.log"
    with os.fdopen(os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as log:
        try:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log), mock.patch.object(subprocess, "Popen", side_effect=popen_capture):
                code = worker.main()
        except Exception as exc:
            error = type(exc).__name__
    observations = list(ctrl_observations)
    for child in children:
        info = json.loads(child["ready"].read_text()) if child["ready"].exists() else {}
        db = info.get("db", "")
        exists = None
        if re.fullmatch(r"auth5_[0-9a-f]{8}", db):
            exists = worker.A.psql(worker.A.DSN_BASE + "/postgres?sslmode=disable",
                "SELECT EXISTS (SELECT 1 FROM pg_database WHERE datname='" + db + "')") == "t"
        descendants_gone = bool(info) and all(not alive(info[name]) for name in ("coder_pid", "kc_pid"))
        expected_exit = child["proc"].returncode == 0 if child["kind"] == "normal" else child["proc"].returncode in (-2, 130)
        observations.append({"case": child["kind"] + "-owned-resources-gone", "passed": expected_exit and exists is False and descendants_gone,
                             "exit": child["proc"].returncode, "owned_db_remaining": exists, "coder_and_keycloak_gone": descendants_gone})
        if child["kind"] == "normal":
            files = [child["out"] / name for name in ("coderd.log", "keycloak.log", "results.json")]
            config = [child["out"] / name for name in ("coder-config", "coder-cache")]
            modes_ok = child["out"].stat().st_mode & 0o777 == 0o700 and all(p.exists() and p.stat().st_mode & 0o777 == 0o600 for p in files) and all(p.is_dir() and p.stat().st_mode & 0o777 == 0o700 for p in config)
            observations.append({"case": "normal-private-files-and-actual-config-cache", "passed": modes_ok})
    result = {"worker_exit": code, "error_type": error, "worker_cases": worker.RESULTS,
              "worker_passed": sum(x["passed"] for x in worker.RESULTS), "worker_failed": sum(not x["passed"] for x in worker.RESULTS),
              "observations": observations, "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
              "product_source_changed": False, "coordinator_supplied_cleanup": False, "out": str(out)}
    (out / "review.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if code == 0 and error is None and len(children) == 2 and all(row["passed"] for row in observations) else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""E6 evidence: kill ordering, isolated config/cache, real Ctrl-C, DROP failure."""
import json
import os
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path
from unittest import mock

import auth5_oidc as A

RESULTS = []


def record(name, ok, evidence):
    RESULTS.append({"case": name, "passed": bool(ok), "evidence": evidence})
    print(json.dumps(RESULTS[-1]), flush=True)


class FakeProc:
    def __init__(self, ignore_term=True):
        self.killed = False
        self.ignore_term = ignore_term
        self.events = []
        self.waits = []

    def poll(self):
        return 0 if self.killed else None

    def terminate(self):
        self.events.append("terminate")

    def wait(self, timeout=None):
        self.events.append("wait")
        self.waits.append({"killed": self.killed})
        if self.killed:
            return 0
        raise subprocess.TimeoutExpired("fake", timeout)

    def kill(self):
        self.events.append("kill")
        self.killed = True


def final_wait_after_kill(proc):
    return any(w["killed"] for w in proc.waits)


def test_kill_ordering():
    A.OUT.mkdir(parents=True, exist_ok=True)
    fake = FakeProc()
    captured = {}

    def popen(argv, **kwargs):
        captured["argv"] = argv
        captured["env"] = kwargs.get("env", {})
        return fake

    with mock.patch.object(A.subprocess, "Popen", side_effect=popen):
        try:
            A.start_coderd(1, "postgres://invalid/db",
                           {"issuer": "x", "client_id": "x", "secret": "x"}, ready_timeout=1)
        except Exception:
            pass
    isolation = (any("--global-config" in str(a) for a in captured["argv"]) and
                 str(A.OUT) in " ".join(map(str, captured["argv"])) and
                 str(A.OUT) in captured["env"].get("CODER_CACHE_DIRECTORY", ""))
    record("cleanup-kill-then-wait-with-killed-true", fake.killed and final_wait_after_kill(fake),
           {"events": fake.events, "waits": fake.waits})
    record("cleanup-coder-private-config-and-cache", isolation,
           {"argv_has_global_config": any("--global-config" in str(a) for a in captured["argv"]),
            "cache_dir": captured["env"].get("CODER_CACHE_DIRECTORY", "")})
    # A process that is killed but never waited must be rejected by the predicate.
    bad = FakeProc()
    bad.kill()
    record("cleanup-negative-missing-final-wait-rejected", not final_wait_after_kill(bad),
           {"events": bad.events, "waits": bad.waits})


def test_drop_failure():
    A.CLEANUP_FAILURES.clear()
    with mock.patch.object(A, "psql", side_effect=RuntimeError("synthetic drop failure")):
        failures = list(A.cleanup_databases(["synthetic_db"]))
    ok = len(failures) == 1 and "synthetic_db" in failures[0]
    A.CLEANUP_FAILURES.clear()
    record("cleanup-drop-failure-reported", ok, {"failures": len(failures)})


def pg_databases():
    out = subprocess.run([str(Path(A.PG_BIN) / "psql"), A.DSN_BASE + "/postgres?sslmode=disable",
                          "-tAc", "SELECT datname FROM pg_database WHERE datname LIKE 'auth5%'"],
                         capture_output=True, text=True,
                         env=dict(os.environ, LD_LIBRARY_PATH=A.PG_LIB))
    return set(out.stdout.split())


def test_ctrl_c():
    ready = A.OUT / ("ready-" + uuid.uuid4().hex[:8] + ".json")
    A.OUT.mkdir(parents=True, exist_ok=True)
    before = pg_databases()
    env = dict(os.environ, AUTH5_READY_FILE=str(ready))
    proc = subprocess.Popen([sys.executable, str(Path(__file__).parent / "auth5_oidc.py")],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    owned_db = None
    try:
        for _ in range(600):
            if ready.exists():
                info = json.loads(ready.read_text())
                owned_db = info.get("db")
                break
            if proc.poll() is not None:
                break
            time.sleep(0.5)
        alive_before = proc.poll() is None
        db_existed = owned_db in pg_databases() if owned_db else False
        record("cleanup-ctrl-c-handshake-before-signal",
               ready.exists() and alive_before and db_existed,
               {"ready": ready.exists(), "alive": alive_before, "db": owned_db, "db_existed": db_existed})
        if ready.exists() and alive_before:
            proc.send_signal(signal.SIGINT)
        try:
            code = proc.wait(timeout=90)
        except subprocess.TimeoutExpired:
            proc.kill()
            code = proc.wait()
        time.sleep(1)
        leftover = pg_databases() & ({owned_db} if owned_db else set())
        record("cleanup-ctrl-c-no-owned-residue", code is not None and not leftover,
               {"exit": code, "owned_db": owned_db, "leftover": sorted(leftover)})
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_normal_run():
    r = subprocess.run([sys.executable, str(Path(__file__).parent / "auth5_oidc.py")],
                       capture_output=True, text=True, timeout=290, env=dict(os.environ))
    record("cleanup-normal-run-exit0", r.returncode == 0, {"exit": r.returncode})


def main():
    test_kill_ordering()
    test_drop_failure()
    test_ctrl_c()
    test_normal_run()
    return 0 if all(c["passed"] for c in RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())

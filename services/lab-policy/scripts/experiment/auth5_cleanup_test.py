#!/usr/bin/env python3
"""E6 cleanup evidence: normal end, startup failure, forced kill, Ctrl-C, DROP error."""
import json
import os
import signal
import socket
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
    def __init__(self):
        self.killed = False
        self.waits = 0

    def poll(self):
        return 0 if self.killed else None

    def terminate(self):
        pass  # deliberately ignores SIGTERM

    def wait(self, timeout=None):
        self.waits += 1
        if self.killed:
            return 0
        raise subprocess.TimeoutExpired("fake", timeout)

    def kill(self):
        self.killed = True


def test_forced_kill():
    A.OUT.mkdir(parents=True, exist_ok=True)
    fake = FakeProc()
    with mock.patch.object(A.subprocess, "Popen", return_value=fake):
        try:
            A.start_coderd(1, "postgres://invalid/db", {"issuer": "x", "client_id": "x", "secret": "x"},
                           ready_timeout=1)
        except Exception:
            pass
    record("cleanup-terminate-ignored-kill-waits", fake.killed and fake.waits >= 1,
           {"killed": fake.killed, "waits": fake.waits})


def test_drop_failure():
    A.CLEANUP_FAILURES.clear()
    with mock.patch.object(A, "psql", side_effect=RuntimeError("synthetic drop failure")):
        failures = list(A.cleanup_databases(["synthetic_db"]))
    ok = len(failures) == 1 and "synthetic_db" in failures[0]
    A.CLEANUP_FAILURES.clear()
    record("cleanup-drop-failure-reported", ok, {"failures": len(failures)})


def test_normal_run():
    r = subprocess.run([sys.executable, str(Path(__file__).parent / "auth5_oidc.py")],
                       capture_output=True, text=True, timeout=280,
                       env=dict(os.environ))
    record("cleanup-normal-run-exit0", r.returncode == 0, {"exit": r.returncode})


def test_ctrl_c():
    before = subprocess.run([str(Path(A.PG_BIN) / "psql"), A.DSN_BASE + "/postgres?sslmode=disable", "-tAc",
                             "SELECT datname FROM pg_database WHERE datname LIKE 'auth5%'"],
                            capture_output=True, text=True,
                            env=dict(os.environ, LD_LIBRARY_PATH=A.PG_LIB)).stdout.split()
    proc = subprocess.Popen([sys.executable, str(Path(__file__).parent / "auth5_oidc.py")],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env=dict(os.environ))
    time.sleep(30)
    proc.send_signal(signal.SIGINT)
    try:
        proc.wait(timeout=40)
    except subprocess.TimeoutExpired:
        proc.kill()
    time.sleep(2)
    after = subprocess.run([str(Path(A.PG_BIN) / "psql"), A.DSN_BASE + "/postgres?sslmode=disable", "-tAc",
                            "SELECT datname FROM pg_database WHERE datname LIKE 'auth5%'"],
                           capture_output=True, text=True,
                           env=dict(os.environ, LD_LIBRARY_PATH=A.PG_LIB)).stdout.split()
    leftovers = [db for db in after if db not in before]
    record("cleanup-real-ctrl-c-no-residue", proc.returncode is not None and not leftovers,
           {"exit": proc.returncode, "leftover_dbs": leftovers})


def main():
    test_forced_kill()
    test_drop_failure()
    test_normal_run()
    test_ctrl_c()
    return 0 if all(c["passed"] for c in RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())

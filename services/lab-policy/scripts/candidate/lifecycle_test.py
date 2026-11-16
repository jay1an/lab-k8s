#!/usr/bin/env python3
"""R7F lifecycle evidence: TERM during startup, TTL, child exit, DROP, bad origins."""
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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "experiment"))
import auth5_oidc as A  # noqa: E402
import run_candidate as C  # noqa: E402

RESULTS = []
SCRIPT = str(HERE / "run_candidate.py")


def record(name, ok, evidence):
    RESULTS.append({"case": name, "passed": bool(ok), "evidence": evidence})
    print(json.dumps(RESULTS[-1]), flush=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def dbs():
    out = A.psql(A.DSN_BASE + "/postgres?sslmode=disable",
                 "SELECT datname FROM pg_database WHERE datname LIKE 'r7coder_%' OR datname LIKE 'r7policy_%'")
    return set(out.split())


def runs():
    return [Path(p) for p in (A.ROOT / "target" / "identity-candidate").glob("cand-*")]


def stage_of(run_dir):
    try:
        return json.loads((run_dir / "stage.json").read_text()).get("stage")
    except Exception:
        return None


def wait_for(fn, timeout):
    end = time.time() + timeout
    while time.time() < end:
        value = fn()
        if value:
            return value
        time.sleep(0.2)
    return None


def spawn(origin, extra=None):
    log = open(A.ROOT / "target" / ("life-" + uuid.uuid4().hex[:6] + ".log"), "w")
    proc = subprocess.Popen([sys.executable, SCRIPT, "--public-origin", origin] + (extra or []),
                            stdout=log, stderr=subprocess.STDOUT,
                            env=dict(os.environ))
    return proc


def children(pid):
    out = subprocess.run(["ps", "--ppid", str(pid), "-o", "pid="], capture_output=True, text=True)
    return [int(x) for x in out.stdout.split()]


def test_term_during_startup():
    before = dbs()
    port = free_port()
    origin = f"http://127.0.0.1:{port}"
    proc = spawn(origin)
    stage_found = None
    for _ in range(300):
        runs_now = sorted(runs(), key=lambda p: p.stat().st_mtime)
        if runs_now:
            st = stage_of(runs_now[-1])
            if st in ("coder_ready", "policy_starting", "policy_ready"):
                stage_found = st
                break
        if proc.poll() is not None:
            break
        time.sleep(0.2)
    if stage_found:
        proc.send_signal(signal.SIGTERM)
    try:
        code = proc.wait(timeout=120)
    except subprocess.TimeoutExpired:
        proc.kill(); code = proc.wait()
    time.sleep(2)
    remaining = dbs() - before
    handoffs = [p for p in runs() if (p / "handoff.json").exists()]
    record("lifecycle-term-during-startup",
           stage_found is not None and code != 0 and not remaining and not handoffs,
           {"stage": stage_found, "exit": code, "new_dbs": sorted(remaining),
            "handoff_exists": bool(handoffs)})


def test_short_ttl():
    before = dbs()
    port = free_port()
    origin = f"http://127.0.0.1:{port}"
    proc = spawn(origin, ["--ttl-seconds", "4"])
    ready = wait_for(lambda: any((p / "handoff.json").exists() for p in runs()), 120)
    if ready:
        try:
            code = proc.wait(timeout=40)
        except subprocess.TimeoutExpired:
            proc.kill(); code = proc.wait()
    else:
        code = proc.wait(timeout=10)
    time.sleep(2)
    remaining = dbs() - before
    handoffs = [p for p in runs() if (p / "handoff.json").exists()]
    record("lifecycle-short-ttl-retires",
           ready and code == 0 and not remaining and not handoffs,
           {"ready": bool(ready), "exit": code, "new_dbs": sorted(remaining), "handoff": bool(handoffs)})


def test_child_exit():
    before = dbs()
    port = free_port()
    origin = f"http://127.0.0.1:{port}"
    proc = spawn(origin, ["--ttl-seconds", "120"])
    ready = wait_for(lambda: any((p / "handoff.json").exists() for p in runs()), 120)
    killed = None
    if ready:
        kids = []
        for _ in range(50):
            kids = children(proc.pid)
            if kids:
                break
            time.sleep(0.2)
        if kids:
            killed = kids[0]
            os.kill(killed, signal.SIGKILL)
    try:
        code = proc.wait(timeout=60)
    except subprocess.TimeoutExpired:
        proc.kill(); code = proc.wait()
    time.sleep(2)
    remaining = dbs() - before
    handoffs = [p for p in runs() if (p / "handoff.json").exists()]
    record("lifecycle-child-exit-nonzero",
           bool(killed) and code != 0 and not remaining and not handoffs,
           {"killed": killed, "exit": code, "new_dbs": sorted(remaining), "handoff": bool(handoffs)})


def test_drop_failure_nonzero():
    C.CLEANUP_FAILURES.clear()
    def fake_run(args):
        C.CLEANUP_FAILURES.append("synthetic drop failure")
        return 0
    with mock.patch.object(C, "run", side_effect=fake_run), \
         mock.patch.object(sys, "argv", ["run_candidate.py"]):
        record("lifecycle-drop-failure-nonzero", C.main() == 1, {"returncode": 1})
    C.CLEANUP_FAILURES.clear()


def test_bad_origins():
    before_dirs = len(runs())
    before_dbs = dbs()
    bad = ["http://u@127.0.0.1:1", "http://:@127.0.0.1:1", "http://127.0.0.1:1/path",
           "http://127.0.0.1:1?x=1", "http://127.0.0.1", "https://127.0.0.1:1"]
    codes = []
    for origin in bad:
        r = subprocess.run([sys.executable, SCRIPT, "--public-origin", origin],
                           capture_output=True, text=True, timeout=20)
        codes.append(r.returncode)
    record("lifecycle-bad-origin-rejected-before-resources",
           all(c != 0 for c in codes) and len(runs()) == before_dirs and dbs() == before_dbs,
           {"codes": codes, "new_dirs": len(runs()) - before_dirs, "new_dbs": sorted(dbs() - before_dbs)})


def main():
    test_bad_origins()
    test_term_during_startup()
    test_short_ttl()
    test_child_exit()
    test_drop_failure_nonzero()
    return 0 if all(c["passed"] for c in RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())

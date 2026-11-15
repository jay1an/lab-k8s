#!/usr/bin/env python3
"""Check whether worker cleanup tests reject counterexamples. No real services."""
import argparse
import contextlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from unittest import mock
import uuid

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker-test", type=Path, default=ROOT / "services/lab-policy/scripts/experiment/auth5_cleanup_test.py")
    args = parser.parse_args()
    source = args.worker_test.resolve()
    out = ROOT / "target/review-round6-auth-finish" / ("cleanup-claims-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    sys.path.insert(0, str(source.parent))
    spec = importlib.util.spec_from_file_location("worker_cleanup", source)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    worker.A.OUT = out
    claims, fake_children = [], []
    original_fake = worker.FakeProc

    class TracedFake(original_fake):
        def __init__(self):
            super().__init__()
            self.wait_phases = []
            fake_children.append(self)

        def wait(self, timeout=None):
            self.wait_phases.append("after-kill" if self.killed else "before-kill")
            return super().wait(timeout)

    log_path = out / "private-test.log"
    with open(log_path, "w") as log:
        log_path.chmod(0o600)
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            with mock.patch.object(worker, "FakeProc", TracedFake), \
                    mock.patch.object(worker.A, "wait", side_effect=RuntimeError("synthetic startup failure")):
                kill_test = getattr(worker, "test_forced_kill", None) or worker.test_kill_ordering
                kill_test()
            fake = fake_children[0]
            claims.append({"case": "forced-kill-test-requires-wait-after-kill", "passed": "after-kill" in fake.wait_phases,
                           "worker_claim_passed": worker.RESULTS[0]["passed"], "wait_phases": fake.wait_phases})

            class FinishedChild:
                returncode = 0

                def send_signal(self, value):
                    pass  # The child is already finished; no live process receives it.

                def wait(self, timeout=None):
                    return 0

                def kill(self):
                    pass

                def poll(self):
                    return 0

            ctrl_start = len(worker.RESULTS)
            with mock.patch.object(worker.subprocess, "Popen", return_value=FinishedChild()), \
                    mock.patch.object(worker.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout="", stderr="")), \
                    mock.patch.object(worker.time, "sleep", return_value=None):
                worker.test_ctrl_c()
            accepted_finished = all(row["passed"] for row in worker.RESULTS[ctrl_start:])
            claims.append({"case": "ctrl-c-test-rejects-already-finished-child", "passed": not accepted_finished,
                           "worker_claim_passed": accepted_finished, "child_was_already_finished": True})

            worker.A.CLEANUP_FAILURES.clear()
            with mock.patch.object(worker.A, "psql", side_effect=RuntimeError("synthetic drop failure")):
                failures = list(worker.A.cleanup_databases(["synthetic_db"]))
            with mock.patch.object(worker.A, "run_session", return_value=0):
                code = worker.A.main()
            claims.append({"case": "database-cleanup-failure-makes-main-fail", "passed": len(failures) == 1 and code == 1,
                           "failure_count": len(failures), "main_exit": code})
            worker.A.CLEANUP_FAILURES.clear()
    result = {"cases": claims, "real_processes_started": 0, "database_requests": 0,
              "product_source_changed": False, "out": str(out)}
    (out / "review.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if all(row["passed"] for row in claims) else 1


if __name__ == "__main__":
    raise SystemExit(main())

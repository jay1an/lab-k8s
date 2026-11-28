#!/usr/bin/env python3
"""Exercise the actual helper binary against an owned loopback HTTP server."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

p = argparse.ArgumentParser()
p.add_argument("--binary", type=Path, required=True)
args = p.parse_args()
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "target/review-r28"
OUT.mkdir(mode=0o700, parents=True, exist_ok=True)
REASON = "previous_instance_still_live"
identity = {"owner_id": "11111111-1111-4111-8111-111111111111",
            "template_id": "22222222-2222-4222-8222-222222222222", "transition": "start"}


def case(name, status=409, error=None, *, succeeds=False, cancel=False, late=False):
    calls = []
    entered = threading.Event()
    conflict = {"code": "CONFLICT", "message": "test", "details": {"reason": REASON}}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            calls.append(self.rfile.read(int(self.headers["Content-Length"])))
            entered.set()
            success = (succeeds and len(calls) >= 3) or (late and len(calls) >= 2)
            body = {"allow": True, "spec_revision": 1,
                    "build_id": "44444444-4444-4444-8444-444444444444",
                    "namespace": "coder-u-test", "home_claim": "home-test", "home_volume": "pv-test",
                    "uid": 31011, "gid": 31011, "reservation": {"id": "test-reservation"}}
            if success and late:
                time.sleep(0.4)
            data = json.dumps(body if success else error if error is not None else conflict).encode()
            if error == "malformed":
                data = b'{"code":"CONFLICT",'
            self.send_response(200 if success else status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.02))
    thread.start()
    process = None
    try:
        window = "100" if late else "1200"
        env = {**os.environ, "LAB_POLICY_INTERNAL_URL": f"http://127.0.0.1:{server.server_port}",
               "LAB_POLICY_PROVISIONER_TOKEN": "qa-token-must-not-be-logged",
               "CODER_WORKSPACE_ID": "33333333-3333-4333-8333-333333333333",
               "CODER_WORKSPACE_BUILD_ID": "44444444-4444-4444-8444-444444444444",
               "LAB_POLICY_RETRY_WINDOW_MS": window,
               "LAB_POLICY_RETRY_INITIAL_MS": "200" if late else "500" if cancel else "10"}
        start = time.monotonic()
        process = subprocess.Popen([str(args.binary.resolve())], env=env, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if cancel:
            process.stdin.write(json.dumps(identity))
            process.stdin.close()
            process.stdin = None
            assert entered.wait(2), "helper did not reach owned server"
            time.sleep(0.04)
            process.send_signal(signal.SIGTERM)
            stdout, stderr = process.communicate(timeout=3)
        else:
            stdout, stderr = process.communicate(json.dumps(identity), timeout=3)
        elapsed = time.monotonic() - start
        success_json = None
        if stdout:
            try:
                success_json = json.loads(stdout)
            except ValueError:
                pass
        if succeeds:
            passed = process.returncode == 0 and len(calls) == 3 and len(set(calls)) == 1 and isinstance(success_json, dict)
        elif late:
            passed = process.returncode != 0 and not stdout and elapsed < 0.3
        else:
            passed = process.returncode != 0 and not stdout and len(calls) == 1 and elapsed < 0.5
        passed = passed and "qa-token-must-not-be-logged" not in stdout + stderr
        return {"name": name, "passed": passed, "calls": len(calls), "elapsed": round(elapsed, 3),
                "exit": process.returncode, "stdout_json": bool(success_json), "stderr": stderr}
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=3)
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


results = [case("exact-conflict-then-success", succeeds=True)]
for name, status, body in [
    ("401-not-retried", 401, None), ("403-not-retried", 403, None),
    ("500-not-retried", 500, None),
    ("other-code-not-retried", 409, {"code": "OTHER", "details": {"reason": REASON}}),
    ("missing-reason-not-retried", 409, {"code": "CONFLICT"}),
    ("top-level-reason-not-retried", 409, {"code": "CONFLICT", "reason": REASON}),
    ("malformed-not-retried", 409, "malformed"),
]:
    results.append(case(name, status, body))
results.append(case("SIGTERM-cancels-wait", cancel=True))
results.append(case("total-window-includes-late-request", late=True))
(OUT / "helper-boundaries.json").write_text(json.dumps(results, indent=2) + "\n")
for row in results:
    print(json.dumps({k: v for k, v in row.items() if k != "stderr"}))
raise SystemExit(0 if all(r["passed"] for r in results) else 1)

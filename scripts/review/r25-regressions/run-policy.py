#!/usr/bin/env python3
"""Run the R25 fallback checks in a new loopback-only scratch database."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import subprocess
import socket
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
PG = Path("/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin/psql")
PG_LIB = "/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu"


@contextlib.contextmanager
def isolated_postgres(out):
    env = {**os.environ, "LD_LIBRARY_PATH": PG_LIB}
    with tempfile.TemporaryDirectory(dir=out, prefix="pg-") as directory:
        run = Path(directory)
        data = run / "data"
        subprocess.run([str(PG.with_name("initdb")), "-D", str(data), "-U", "labpolicy",
                        "--auth=trust", "--encoding=UTF8", "--locale=C"], env=env,
                       capture_output=True, text=True, check=True, timeout=30)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        log = (run / "postgres.log").open("w")
        proc = subprocess.Popen([str(PG.with_name("postgres")), "-D", str(data), "-p", str(port),
                                 "-k", "", "-c", "listen_addresses=127.0.0.1"],
                                env=env, stdout=log, stderr=subprocess.STDOUT)
        base = f"postgres://labpolicy@127.0.0.1:{port}/"
        try:
            for _ in range(50):
                ready = subprocess.run([str(PG), base + "postgres?sslmode=disable", "-tAc", "SELECT 1"],
                                       env=env, capture_output=True, timeout=2)
                if ready.returncode == 0:
                    break
                if proc.poll() is not None:
                    raise RuntimeError("the private PostgreSQL exited during startup")
                time.sleep(0.1)
            else:
                raise RuntimeError("the private PostgreSQL did not become ready")
            yield base, env
        finally:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=10)
            finally:
                log.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    source = args.source.resolve() / "services/lab-policy"
    out = ROOT / "target/review-r25"
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = "r25_review_" + uuid.uuid4().hex[:12]
    with isolated_postgres(out) as (base, env):
        return run_checks(source, out, db, base, env)


def run_checks(source, out, db, base, env):

    def sql(query):
        subprocess.run([str(PG), base + "postgres?sslmode=disable", "-v", "ON_ERROR_STOP=1", "-tAc", query],
                       env=env, capture_output=True, text=True, check=True, timeout=15)

    sql("CREATE DATABASE " + db)
    try:
        with tempfile.TemporaryDirectory(dir=out, prefix="overlay-") as d:
            overlay = Path(d) / "overlay.json"
            overlay.write_text(json.dumps({"Replace": {
                str(source / "internal/httpapi/coordinator_r25_fallback_test.go"):
                    str(HERE / "disk_fallback_test.go")}}))
            test_env = {**env, "GOTOOLCHAIN": "local", "GOPROXY": "off",
                        "LAB_POLICY_TEST_DSN": base + db + "?sslmode=disable"}
            result = subprocess.run(["/home/jay1an/coder/tools/go/bin/go", "test", "-json",
                "-overlay=" + str(overlay), "./internal/httpapi", "./internal/store",
                "-run", "TestCoordinatorR25|TestHomeDiskObservation|TestR23HomeDiskUsageMetadataSelection",
                "-count=1", "-timeout=40s"], cwd=source, env=test_env,
                capture_output=True, text=True, timeout=90)
            (out / "policy-regressions.log").write_text(result.stdout + result.stderr)
            events = []
            for line in result.stdout.splitlines():
                try:
                    events.append(json.loads(line))
                except ValueError:
                    pass
            tests = [e for e in events if e.get("Test") and e.get("Action") in ("pass", "fail", "skip")]
            for e in tests:
                print(json.dumps({k: e[k] for k in ("Action", "Test", "Elapsed") if k in e}))
            for e in events:
                if e.get("Action") == "output" and "disappeared" in e.get("Output", ""):
                    print(e["Output"].strip())
            if result.returncode and not any(e.get("Action") == "fail" for e in tests):
                print((result.stdout + result.stderr)[-2000:])
            if not tests or any(e["Action"] == "skip" for e in tests):
                raise RuntimeError("the required database cases did not execute")
            return result.returncode
    finally:
        sql("DROP DATABASE " + db + " WITH (FORCE)")


if __name__ == "__main__":
    raise SystemExit(main())

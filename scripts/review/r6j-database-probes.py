#!/usr/bin/env python3
"""Test W1 against a real official-Coder schema and synthetic dump/restore.

No real Coder data, cluster mutation or production restore. Only random
loopback databases are created and removed. Password/file values never print.
"""
import importlib.util
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[2]
PG = Path("/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin")
CODER = "/home/jay1an/coder/snapshot-2026-11-13/server/coder-2.38.7/binaries/coder"
OUT = ROOT / "target/review-round6-joint"
ENV = dict(os.environ, LD_LIBRARY_PATH="/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu")
ENV["PATH"] = str(PG) + os.pathsep + ENV["PATH"]
DSN = "postgres://labpolicy@127.0.0.1:55432/"
ROWS = []


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(argv, **kwargs):
    result = subprocess.run([str(a) for a in argv], env=ENV, capture_output=True, text=True, timeout=60, **kwargs)
    if result.returncode:
        raise RuntimeError(result.stderr[-250:])
    return result.stdout


def psql(sql, db="postgres"):
    return run([PG / "psql", DSN + db + "?sslmode=disable", "-v", "ON_ERROR_STOP=1", "-tAc", sql])


def record(name, passed, evidence):
    row = dict(case=name, passed=bool(passed), evidence=evidence)
    ROWS.append(row)
    print(json.dumps(row), flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ["LD_LIBRARY_PATH"] = ENV["LD_LIBRARY_PATH"]
    os.environ.update(CODER_BIN=CODER, PG_DSN_BASE=DSN + "postgres?sslmode=disable")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        os.environ["PORT"] = str(sock.getsockname()[1])
    compat = load("r6j_compat", ROOT / "services/lab-policy/scripts/r6-compat.py")
    verifier = load("r6j_fingerprint", ROOT / "deploy/platform/postgres/db-verify.py")
    created = []
    proc = None
    try:
        dbs = ["coord_j_" + uuid.uuid4().hex[:10] for _ in range(4)]
        for db in dbs:
            psql("CREATE DATABASE " + db)
            created.append(db)
        src, dst, empty_a, empty_b = dbs
        def compare(a, b):
            return verifier.compare_fingerprints(str(PG / "psql"), DSN + a + "?sslmode=disable", DSN + b + "?sslmode=disable")
        result = compare(empty_a, empty_b)
        record("W1-rejects-two-missing-Coder-schemas", not result["ok"], {"reported_ok": result["ok"]})
        with open(OUT / "coderd-schema-probe.log", "w") as log:
            proc = subprocess.Popen([CODER, "server", "--postgres-url", DSN + src + "?sslmode=disable",
                                     "--http-address", f"127.0.0.1:{compat.PORT}", "--access-url", compat.URL,
                                     "--provisioner-daemons", "0", "--telemetry=false"], env=ENV, stdout=log, stderr=subprocess.STDOUT)
            compat.wait_ready()
            status, _, body = compat.call("POST", "/api/v2/users/first", {
                "username": "review", "email": "review@users.coder.invalid", "password": "ValidPassw0rd!"})
            if status != 201:
                raise RuntimeError("synthetic first user could not be created")
            user_id = json.loads(body)["user_id"]
            proc.send_signal(signal.SIGTERM)
            proc.wait(timeout=10)
            proc = None
        psql("INSERT INTO files(hash,created_at,created_by,mimetype,data) VALUES ('" + "a" * 64 +
              "',now(),'" + user_id + "','application/x-tar',decode('616263','hex'))", src)
        sql = run([PG / "pg_dump", "--no-owner", "--no-privileges", DSN + src + "?sslmode=disable"])
        run([PG / "psql", DSN + dst + "?sslmode=disable", "-v", "ON_ERROR_STOP=1", "-q"], input=sql)
        result = compare(src, dst)
        record("W1-official-schema-dump-restore-matches", result["ok"], {"problems": result["problems"]})
        psql("UPDATE users SET hashed_password=decode('deadbeef','hex') WHERE id='" + user_id + "'", dst)
        result = compare(src, dst)
        record("W1-detects-password-hash-drift", not result["ok"], {"problems": result["problems"]})
        psql("UPDATE files SET data=decode('646566','hex')", dst)
        result = compare(src, dst)
        record("W1-detects-file-data-drift", not result["ok"], {"problems": result["problems"]})
        psql("UPDATE users SET status='suspended' WHERE id='" + user_id + "'", dst)
        result = compare(src, dst)
        record("W1-detects-user-status-drift-control", not result["ok"], {"problems": result["problems"]})
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        for db in reversed(created):
            psql("DROP DATABASE " + db + " WITH (FORCE)")
    (OUT / "database-probes.json").write_text(json.dumps(ROWS, indent=2) + "\n")
    print(json.dumps({"passed": sum(r["passed"] for r in ROWS), "failed": sum(not r["passed"] for r in ROWS)}))
    return int(any(not r["passed"] for r in ROWS))


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Check Community tokens against fixed official Coder on loopback synthetic DB.

Token values stay in memory; only HTTP statuses, scope names and messages print.
This deliberately probes normal-user scoped API tokens as well as the Premium
service-account feature. It never accesses the real cluster or Coder database.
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
OUT = ROOT / "target/review-round6"
BIN = "/home/jay1an/coder/snapshot-2026-11-13/server/coder-2.38.7/binaries/coder"
PG = "/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin"
os.environ["CODER_BIN"] = BIN
os.environ["PG_DSN_BASE"] = "postgres://labpolicy@127.0.0.1:55432/postgres?sslmode=disable"
os.environ["PATH"] = PG + os.pathsep + os.environ["PATH"]
os.environ["LD_LIBRARY_PATH"] = "/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu"
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    os.environ["PORT"] = str(sock.getsockname()[1])
spec = importlib.util.spec_from_file_location("worker_compat", ROOT / "services/lab-policy/scripts/r6-compat.py")
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
OUT.mkdir(parents=True, exist_ok=True)
db = "coord_coder_r6_" + uuid.uuid4().hex[:10]
worker.psql("CREATE DATABASE " + db)
rows = []


def record(name, status, body):
    data = json.loads(body) if body else {}
    row = {"case": name, "status": status}
    if isinstance(data, dict) and "message" in data:
        row["message"] = data["message"]
        row["validations"] = data.get("validations", [])
        row["detail"] = data.get("detail", "")
    rows.append(row)
    print(json.dumps(row), flush=True)
    return data


with open(OUT / "token-probe-coderd.log", "w") as log:
    proc = subprocess.Popen([BIN, "server", "--postgres-url", worker.BASE_DSN.replace("/postgres?", f"/{db}?"),
                             "--http-address", f"127.0.0.1:{worker.PORT}", "--access-url", worker.URL,
                             "--provisioner-daemons", "0", "--telemetry=false"], stdout=log, stderr=subprocess.STDOUT)
    try:
        worker.wait_ready()
        body = {"email": "coord@users.coder.invalid", "username": "coord", "password": "ValidPassw0rd!"}
        st, _, text = worker.call("POST", "/api/v2/users/first", body)
        created = record("first_user", st, text)
        org_id = created["organization_id"]
        st, _, text = worker.call("POST", "/api/v2/users/login", {"email": body["email"], "password": body["password"]})
        login = record("login", st, text)
        session = login["session_token"]
        scopes = [
            ("read_only", {"scope": "read_only"}),
            ("workspace_read", {"scope": "workspace:read"}),
            ("user_read", {"scope": "user:read"}),
            ("plural_read", {"scopes": ["workspace:read", "template:read", "user:read"]}),
            ("all_control", {"scope": "all"}),
        ]
        for name, scope in scopes:
            st, _, text = worker.call("POST", "/api/v2/users/me/keys/tokens",
                                      {**scope, "token_name": "r6-" + name, "lifetime": 3600000000000}, token=session)
            minted = record(name + ":mint", st, text)
            if st != 201:
                continue
            key = minted["key"]
            for path in ["/api/v2/users/me", "/api/v2/workspaces"]:
                st, _, text = worker.call("GET", path, token=key)
                record(name + ":read:" + path, st, text)
            st, _, text = worker.call("POST", "/api/v2/users", {
                "username": "probe-" + name.replace("_", "-"), "email": name + "@users.coder.invalid",
                "password": "ValidPassw0rd!", "organization_ids": [org_id]}, token=key)
            record(name + ":create_user_must_be_denied", st, text)
        (OUT / "official-token-probe.json").write_text(json.dumps(rows, indent=2) + "\n")
        statuses = {row["case"]: row["status"] for row in rows}
        assert statuses["plural_read:mint"] == 201
        assert statuses["plural_read:read:/api/v2/users/me"] == 200
        assert statuses["plural_read:read:/api/v2/workspaces"] == 200
        assert statuses["plural_read:create_user_must_be_denied"] in (403, 404)
        assert statuses["all_control:create_user_must_be_denied"] == 201
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        worker.psql("DROP DATABASE " + db + " WITH (FORCE)")

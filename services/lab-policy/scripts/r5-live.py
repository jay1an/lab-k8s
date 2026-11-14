#!/usr/bin/env python3
"""End-to-end R5 policy check with the real lab-policy binary.

Starts the production binary with both readers constructed from configuration:

  * a fake W1 resource service (Kubernetes is simulated),
  * a fake fixed-version Coder API (workspaces/agents are simulated),
  * an isolated PostgreSQL database on the loopback test cluster.

Then drives the three public routes over real HTTP, checks success and refusal
paths, and validates the JSON against the frozen v1.2 schema. Nothing here is a
cluster or production test.
"""
import json
import os
import random
import re
import signal
import socket
import string
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SERVICE = ROOT / "services" / "lab-policy"
OUT = SERVICE / "target" / "r5-live"
PG_BIN = os.environ.get("PG_BIN", "")
DSN_BASE = os.environ.get("LAB_POLICY_TEST_DSN", "")
CODER_PORT, RES_PORT, PUB_PORT, INT_PORT = 18712, 18711, 18720, 18721

USER_ID = "11111111-1111-4111-8111-111111111111"
WS_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
SESSION = "live-session-token"


def free(port):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def psql(*args, db="postgres"):
    base = DSN_BASE or "postgres://labpolicy@127.0.0.1:55432/postgres?sslmode=disable"
    m = re.match(r"postgres://([^@]+)@([^/]+)/([^?]+)", base)
    user, host, _ = m.groups()
    env = dict(os.environ)
    if PG_BIN:
        env["PATH"] = PG_BIN + ":" + env["PATH"]
        env["LD_LIBRARY_PATH"] = os.environ.get("PG_LIB", env.get("LD_LIBRARY_PATH", ""))
    h, port = host.split(":")
    return subprocess.run(["psql", "-h", h, "-p", port, "-U", user.split(":")[0], "-d", db, "-tAc", *args],
                          capture_output=True, text=True, env=env, check=True)


class FakeCoder(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Coder-Session-Token") != SESSION:
            return self._json({"message": "unauthorized"}, 401)
        if self.path.startswith("/api/v2/users/me"):
            return self._json({"id": USER_ID, "username": "alice", "status": "active"})
        if self.path.startswith("/api/v2/users/"):
            return self._json({"id": USER_ID, "username": "alice"})
        if self.path.startswith("/api/v2/workspaces?"):
            return self._json({"workspaces": [workspace()], "count": 1})
        if self.path.startswith("/api/v2/workspaces/"):
            return self._json(workspace())
        return self._json({"message": "not found"}, 404)


def workspace():
    return {"id": WS_ID, "owner_id": USER_ID, "owner_name": "alice", "name": "alice-dev",
            "latest_build": {"id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "status": "running",
                             "resources": [{"agents": []}]}}


class FakeResources(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer read-token":
            self.send_response(401)
            self.end_headers()
            return
        if self.path != "/internal/v1/resources/snapshot":
            self.send_response(404)
            self.end_headers()
            return
        body = (ROOT / "contracts" / "portal-resources-access" / "v1.2" / "examples" /
                "resources-mixed-synthetic.json").read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def get(url, session=None):
    req = urllib.request.Request(url)
    if session:
        req.add_header("Coder-Session-Token", session)
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def main():
    if not free(PUB_PORT) or not free(INT_PORT) or not free(CODER_PORT) or not free(RES_PORT):
        sys.exit("a required loopback port is busy")
    OUT.mkdir(parents=True, exist_ok=True)
    db = "r5live_" + "".join(random.choice(string.ascii_lowercase) for _ in range(8))
    psql("CREATE DATABASE " + db)
    procs = []
    try:
        coder = ThreadingHTTPServer(("127.0.0.1", CODER_PORT), FakeCoder)
        res = ThreadingHTTPServer(("127.0.0.1", RES_PORT), FakeResources)
        for srv in (coder, res):
            threading.Thread(target=srv.serve_forever, daemon=True).start()

        bin_path = OUT / "lab-policy"
        subprocess.run(["go", "build", "-o", str(bin_path), "./cmd/lab-policy"], cwd=SERVICE, check=True)
        env = dict(os.environ)
        env.update({
            "LAB_POLICY_DATABASE_URL": f"postgres://labpolicy@127.0.0.1:55432/{db}?sslmode=disable",
            "LAB_POLICY_PUBLIC_LISTEN": f"127.0.0.1:{PUB_PORT}",
            "LAB_POLICY_INTERNAL_LISTEN": f"127.0.0.1:{INT_PORT}",
            "LAB_POLICY_CODER_URL": f"http://127.0.0.1:{CODER_PORT}",
            "LAB_POLICY_CODER_TOKEN": SESSION,
            "LAB_POLICY_CODER_ACCESS_URL": "https://coder.lab.internal",
            "LAB_POLICY_CODER_APP_HOSTNAME": "*.apps.lab.internal",
            "LAB_POLICY_RESOURCES_URL": f"http://127.0.0.1:{RES_PORT}",
            "LAB_POLICY_RESOURCES_TOKEN": "read-token",
            "LAB_POLICY_CSRF_KEY": "0123456789abcdef0123456789abcdef",
            "LAB_POLICY_ALLOWED_ORIGINS": "https://lab.example",
            "LAB_POLICY_SERVICE_TOKENS": "runtime:" + "r" * 24,
        })
        log = open(OUT / "policy.log", "w")
        p = subprocess.Popen([str(bin_path)], env=env, stdout=log, stderr=subprocess.STDOUT)
        procs.append(p)
        base = f"http://127.0.0.1:{PUB_PORT}/api/v2/lab/platform"
        for _ in range(50):
            try:
                if get(f"http://127.0.0.1:{PUB_PORT}/healthz")[0] == 200:
                    break
            except Exception:
                pass
            time.sleep(0.1)
        else:
            sys.exit("policy did not start: " + (OUT / "policy.log").read_text()[-800:])

        # Self-check the fakes so a 503 cannot be blamed on them silently.
        direct = urllib.request.Request(f"http://127.0.0.1:{RES_PORT}/internal/v1/resources/snapshot")
        direct.add_header("Authorization", "Bearer read-token")
        with urllib.request.urlopen(direct, timeout=5) as r:
            assert r.status == 200, "fake resources not serving"
            fake_body = r.read()
        print("fake resources bytes:", len(fake_body))

        results = {}
        status, headers, body = get(base + "/resources/snapshot", SESSION)
        print("resources status:", status)
        results["resources"] = (status, body)
        assert status == 200, body
        assert headers.get("Cache-Control") == "private, no-store", headers
        (OUT / "resources.json").write_bytes(body)

        status, _, body = get(base + "/workspaces", SESSION)
        print("workspaces status:", status)
        results["workspaces"] = (status, body)
        assert status == 200, body
        (OUT / "workspaces.json").write_bytes(body)

        status, _, body = get(base + f"/workspaces/{WS_ID}/connections", SESSION)
        print("connections status:", status)
        results["connections"] = (status, body)
        assert status == 200, body
        (OUT / "connections.json").write_bytes(body)

        assert get(base + "/resources/snapshot")[0] == 401, "anonymous accepted"
        assert get(base + f"/workspaces/{'0'*8}-0000-4000-8000-{'0'*12}/connections", SESSION)[0] == 404, "unknown workspace"
        # Stop the resource fake: the public route must fail closed, not invent data.
        res.shutdown()
        assert get(base + "/resources/snapshot", SESSION)[0] == 503, "upstream failure not 503"

        # Schema validation against the frozen contract.
        sys.path.insert(0, str(Path(__file__).parent))
        from jsonschema import Draft202012Validator
        contract = json.loads((ROOT / "contracts" / "portal-resources-access.v1.2.openapi.json").read_text())

        def validate(name, path):
            doc = dict(contract)
            doc["$ref"] = "#/components/schemas/" + name
            Draft202012Validator(doc).validate(json.loads(path.read_text()))

        validate("ResourceSnapshot", OUT / "resources.json")
        validate("WorkspaceList", OUT / "workspaces.json")
        validate("WorkspaceConnections", OUT / "connections.json")
        print("live: all three public routes 200 and schema-valid; anonymous 401, unknown 404, outage 503")
        return 0
    finally:
        for p in procs:
            p.send_signal(signal.SIGTERM)
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
        try:
            psql(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
        except Exception as e:
            print("cleanup: could not drop", db, e)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Fault injection into actual publisher logic plus a real private-CA handshake.

No live services, credentials, root or cluster writes. ACL faults intentionally
acknowledge any write method to isolate readback/error handling, not to validate
that method. The strict HTTP method check is in r13f-entry-probes.py.
"""
import contextlib
import argparse
import importlib.util
import io
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[2]
IDENTITY = ROOT / "deploy/candidate-config/identity"
sys.path.insert(0, str(IDENTITY))
from httpclient import Client, Refused


def publisher_fault(tmp, fault):
    spec = importlib.util.spec_from_file_location("r13g_publisher", IDENTITY / "publish_template.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls = []
    def call(base, method, path, body=None, token=None, raw=None, ctype=None):
        calls.append({"method": method, "path": path})
        if path == "/api/v2/entitlements":
            # Protocol-only entitlement, never a claim about the live license.
            value = {"features": {"template_rbac": {"enabled": fault != "unentitled", "entitlement": "entitled"}}}
        elif path == "/api/v2/files":
            value = {"hash": "synthetic-file"}
        elif path.endswith("/templateversions"):
            value = {"id": "synthetic-version", "job": {"id": "synthetic-job"}}
        elif "/provisionerjobs/" in path:
            value = {"status": "succeeded"}
        elif path.endswith("/templates"):
            value = {"id": "synthetic-template", "description": ""}
        elif path.endswith("/acl"):
            user_ids = ["22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333"]
            if fault == "wrong-acl-readback":
                user_ids.append("44444444-4444-4444-8444-444444444444")
            value = ({"users": [{"id": uid, "role": "use"} for uid in user_ids], "group": []}
                     if method == "GET" else {"message": "ok"})
        elif method == "PATCH":
            if fault in ("unknown500", "metadata500"):
                detail = ("execute transaction: update template metadata: database connection unavailable"
                          if fault == "metadata500" else "database connection unavailable")
                return 500, json.dumps({"detail": detail})
            return 403, "{}"
        elif path.startswith("/api/v2/templates/"):
            value = {"id": "synthetic-template", "name": "qa", "description": ""}
        else:
            value = {"id": "synthetic-version", "description": ""}
        return 200, json.dumps(value)
    module.call = call
    config = tmp / (fault + ".json")
    config.write_text(json.dumps({"templates": {"qa": {"publish": True, "name": "qa", "pool": "cpu"}}}))
    old_argv = sys.argv
    old_tokens = {k: os.environ.get(k) for k in ("CODER_ADMIN_TOKEN", "CODER_MEMBER_TOKEN")}
    try:
        os.environ.update(CODER_ADMIN_TOKEN="synthetic-owner", CODER_MEMBER_TOKEN="synthetic-member")
        sys.argv = [str(IDENTITY / "publish_template.py"), str(config), "--coder-url", "http://127.0.0.1:9",
                    "--org-id", "synthetic-org", "--outdir", str(tmp / fault),
                    "--mode", "acl",
                    "--members", "22222222-2222-4222-8222-222222222222,33333333-3333-4333-8333-333333333333", "--apply"]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                result = module.main()
            except (SystemExit, Exception) as exc:
                result = exc.code if isinstance(exc, SystemExit) and isinstance(exc.code, int) else 1
        readback = any(c["method"] == "GET" and c["path"].endswith("/acl") for c in calls)
        injected = (any(c["method"] == "PATCH" and c["path"] == "/api/v2/templates/synthetic-template" for c in calls)
                    if fault in ("unknown500", "metadata500") else readback)
        if fault == "unentitled":
            injected = (any(c["path"] == "/api/v2/entitlements" for c in calls)
                        and not any(c["method"] != "GET" for c in calls))
        return {"name": fault + "-must-not-be-reported-as-accepted",
                "passed": result != 0 and injected, "publisher_exit": result,
                "fault_was_exercised": injected, "acl_readback_requested": readback}
    finally:
        sys.argv = old_argv
        for key, value in old_tokens.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def private_ca(tmp):
    cert, key = tmp / "ca.pem", tmp / "server.key"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-keyout", str(key), "-out", str(cert), "-subj", "/CN=127.0.0.1",
                    "-addext", "subjectAltName=IP:127.0.0.1"], check=True, capture_output=True)
    key.chmod(0o600)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"https://127.0.0.1:{server.server_port}"
    try:
        client = Client(ca_file=cert)
        client.allow(origin)
        trusted = client.request("GET", origin)[0] == 200
        untrusted = Client()
        untrusted.allow(origin)
        try:
            untrusted.request("GET", origin)
            rejected = False
        except Refused:
            rejected = True
        return {"name": "private-CA-TLS-accepts-trusted-and-rejects-untrusted", "passed": trusted and rejected}
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "target/review-r13g")
    out = parser.parse_args().out.resolve()
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="fault-", dir=out) as tmp:
        tmp = Path(tmp)
        rows = [publisher_fault(tmp, fault) for fault in ("unentitled", "unknown500", "metadata500", "wrong-acl-readback")]
        rows.append(private_ca(tmp))
    result = {"live_writes": False, "checks": rows,
              "passed": sum(r["passed"] for r in rows), "failed": sum(not r["passed"] for r in rows)}
    (out / "publisher-errors.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    raise SystemExit(int(result["failed"] > 0))

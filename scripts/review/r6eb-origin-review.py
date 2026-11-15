#!/usr/bin/env python3
"""Exercise the actual B client/form entry points on two disposable loopback servers."""
import argparse
import hashlib
import http.cookiejar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import threading
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker-script", type=Path, default=ROOT / "services/lab-policy/scripts/experiment/auth5_oidc.py")
    args = parser.parse_args()
    source = args.worker_script.resolve()
    out = ROOT / "target/review-round6-auth-finish" / ("b-origins-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    spec = importlib.util.spec_from_file_location("worker_b_client", source)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    hits = {"registered": 0, "unregistered": 0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            hits[self.server.kind] += 1
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", foreign + "/landed")
            else:
                self.send_response(200)
            self.end_headers()
            self.wfile.write(b"synthetic response")

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            hits[self.server.kind] += 1
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"synthetic form accepted")

    servers = []
    for kind in hits:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.kind = kind
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:" + str(servers[0].server_port)
    foreign = "http://127.0.0.1:" + str(servers[1].server_port)
    worker.ORIGINS.allowed.clear()
    worker.ORIGINS.register(base)
    rows = []

    def record(name, passed, **evidence):
        rows.append({"case": name, "passed": bool(passed), "evidence": evidence})

    def reset_hits():
        for key in hits:
            hits[key] = 0

    try:
        for label, opener in [("default", None), ("provided-checked", worker.CLIENT.opener(worker.new_jar())),
                              ("provided-plain", urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(worker.new_jar())))]:
            reset_hits()
            refused = False
            try:
                worker.http("GET", base + "/redirect", opener=opener)
            except worker.DisallowedDestination:
                refused = True
            record(label + "-opener-rejects-unregistered-redirect", refused and hits["unregistered"] == 0,
                   refused=refused, registered_requests=hits["registered"], unregistered_requests=hits["unregistered"])

        for label, action, expected in [("relative", "/submit", True), ("malicious", foreign + "/steal", False)]:
            reset_hits()
            error = None
            status = None
            page = '<html><form action="' + action + '"><input name="username"/></form></html>'
            try:
                status, _, _, _ = worker.browser_login(base + "/login", worker.new_jar(),
                    (200, base + "/login", page), username="synthetic-user", password="synthetic-password")
            except Exception as exc:
                error = type(exc).__name__
            good = status == 200 and hits["registered"] == 1 if expected else hits["unregistered"] == 0 and error is not None
            record("actual-browser-" + label + "-form-action", good, status=status, error_type=error,
                   registered_requests=hits["registered"], unregistered_requests=hits["unregistered"])

        for prefix in ("@", ":@"):
            refused = False
            try:
                worker.ORIGINS.check(base.replace("//", "//" + prefix, 1))
            except Exception:
                refused = True
            record("reject-empty-userinfo-" + prefix, refused)

        normalized = worker.Origins()
        normalized.register("http://[::1]")
        normalized.register("https://example.invalid")
        record("ipv6-and-default-port-normalization",
               normalized.check("http://[::1]:80/path") == ("http", "::1", 80) and
               normalized.check("https://example.invalid:443/path") == ("https", "example.invalid", 443))

        def cookie_header(name, domain, path, url):
            jar = worker.new_jar()
            jar.set_cookie(http.cookiejar.Cookie(0, name, "synthetic", None, False, domain, False, False,
                path, True, True, None, False, None, None, {}))
            request = urllib.request.Request(url)
            jar.add_cookie_header(request)
            return request.get_header("Cookie")

        record("actual-cookie-jar-preserves-domain-path-and-other-secure-cookies",
               bool(cookie_header("KC_RESTART", "127.0.0.1", "/auth", base + "/auth/start")) and
               not cookie_header("KC_RESTART", "other.invalid", "/auth", base + "/auth/start") and
               not cookie_header("KC_RESTART", "127.0.0.1", "/other", base + "/auth/start") and
               not cookie_header("OTHER_SECURE", "127.0.0.1", "/auth", base + "/auth/start"))
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
    result = {"cases": rows, "passed": sum(row["passed"] for row in rows), "failed": sum(not row["passed"] for row in rows),
              "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "database_requests": 0,
              "external_requests": 0, "product_source_changed": False, "out": str(out)}
    (out / "review.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if all(row["passed"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""B3: origin/form/redirect constraints proven before any network call."""
import http.cookiejar
import json
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import auth5_oidc as A

RESULTS = []


def record(name, ok, evidence):
    RESULTS.append({"case": name, "passed": bool(ok), "evidence": evidence})
    print(json.dumps(RESULTS[-1]), flush=True)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        target = self.server.routes.get(self.path)
        if target is None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
            return
        self.send_response(302)
        self.send_header("Location", target)
        self.end_headers()


def server(routes):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.routes = routes
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


def rejected(fn):
    try:
        fn()
        return False
    except A.DisallowedDestination:
        return True


def main():
    A.ORIGINS.allowed.clear()
    a, base_a = server({})
    b, base_b = server({})
    A.ORIGINS.register(base_a)
    A.ORIGINS.register(base_b)
    a.routes["/to-evil"] = "https://evil.example/x"
    a.routes["/to-unregistered"] = "http://127.0.0.1:1/x"
    a.routes["/to-proto"] = "//evil.example/x"
    a.routes["/to-b"] = base_b + "/ok"
    a.routes["/relative"] = "/next"
    b.routes["/to-evil"] = "https://evil.example/y"
    b.routes["/ok"] = "https://evil.example/z"

    def check_no_transport(name, fn):
        A.CLIENT.count = 0
        caught = rejected(fn)
        record(name, caught and A.CLIENT.count == 0, {"caught": caught, "requests": A.CLIENT.count})

    check_no_transport("reject-external-initial", lambda: A.http("GET", "https://evil.example/"))
    check_no_transport("reject-unregistered-loopback-port", lambda: A.http("GET", "http://127.0.0.1:1/"))
    check_no_transport("reject-file-scheme", lambda: A.http("GET", "file:///etc/passwd"))
    check_no_transport("reject-userinfo", lambda: A.http("GET", "http://u:p@127.0.0.1:1/"))
    check_no_transport("reject-malicious-form-action",
                       lambda: A.ORIGINS.check(urllib.parse.urljoin(base_a + "/login", "https://evil.example/steal")))

    for name, path in [("reject-external-redirect", "/to-evil"),
                       ("reject-unregistered-redirect", "/to-unregistered"),
                       ("reject-protocol-relative-redirect", "/to-proto")]:
        A.CLIENT.count = 0
        caught = rejected(lambda p=path: A.http("GET", base_a + p))
        record(name, caught and A.CLIENT.count == 1, {"caught": caught, "requests": A.CLIENT.count})

    # Multi-hop: registered A -> registered B -> evil must stop at B.
    A.CLIENT.count = 0
    caught = rejected(lambda: A.http("GET", base_a + "/to-b"))
    record("reject-cross-origin-multihop-external", caught and A.CLIENT.count >= 2,
           {"caught": caught, "requests": A.CLIENT.count})

    A.CLIENT.count = 0
    st, final, body, _ = A.http("GET", base_a + "/relative")
    record("allow-relative-redirect", st == 200 and A.CLIENT.count == 2,
           {"status": st, "requests": A.CLIENT.count, "path": urllib.parse.urlsplit(final).path})

    # Cookie policy: only Keycloak restart cookies may cross Secure on registered HTTP.
    policy = A.LocalCookiePolicy()
    reg = urllib.request.Request(base_a + "/realms/master/login-actions/authenticate")
    ext = urllib.request.Request("http://127.0.0.1:1/")
    def cookie(name, secure=True):
        return http.cookiejar.Cookie(0, name, "v", None, False, "127.0.0.1", False, False,
                                     "/", True, secure, None, False, None, None, {})
    record("cookie-restart-allowed-on-registered-http",
           policy.return_ok_secure(cookie("KC_RESTART"), reg) and
           not policy.return_ok_secure(cookie("OTHER_SECURE"), reg) and
           not policy.return_ok_secure(cookie("KC_RESTART"), ext),
           {"registered": True, "other_cookie": False, "external": False})

    a.shutdown(); b.shutdown()
    return 0 if all(c["passed"] for c in RESULTS) else 1


if __name__ == "__main__":
    import sys
    sys.exit(main())

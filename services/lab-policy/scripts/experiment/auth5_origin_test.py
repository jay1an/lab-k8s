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

    def _hit(self):
        self.server.hits[self.path] = self.server.hits.get(self.path, 0) + 1

    def do_POST(self):
        self._hit()
        length = int(self.headers.get("Content-Length", "0"))
        self.server.last_body = self.rfile.read(length)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"posted")

    def do_GET(self):
        self._hit()
        if self.path.startswith("/login"):
            action = self.server.form_action
            body = ('<html><body><form action="' + action + '" method="post">'
                    '<input type="hidden" name="execution" value="e1">'
                    '<input name="username"><input name="password"></form></body></html>').encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)
            return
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
    srv.hits = {}
    srv.form_action = "/submit"
    srv.last_body = b""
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

    # Untrusted opener must be rejected before it can bypass redirect checks.
    b.routes["/to-evil"] = "https://evil.example/y"
    plain = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    A.CLIENT.count = 0
    b.hits.clear()
    caught = rejected(lambda: A.http("GET", base_a + "/to-unregistered", opener=plain))
    record("reject-unchecked-opener", caught and A.CLIENT.count == 0 and b.hits == {},
           {"caught": caught, "requests": A.CLIENT.count, "b_hits": b.hits})

    # Relative form action must be resolved by the real browser_login.
    a.form_action = "/submit"
    st, final, body, _ = A.browser_login(base_a + "/login", A.new_jar())
    record("browser-login-relative-form-action", a.hits.get("/submit") == 1 and
           b"username=alice" in a.last_body,
           {"submit_hits": a.hits.get("/submit", 0), "body_has_user": b"username=alice" in a.last_body})

    for name, action in [("absolute-external", "https://evil.example/steal"),
                         ("protocol-relative", "//evil.example/steal"),
                         ("unregistered-port", "http://127.0.0.1:1/steal")]:
        a.form_action = action
        a.hits.clear()
        caught = rejected(lambda: A.browser_login(base_a + "/login", A.new_jar()))
        record("browser-login-rejects-" + name, caught and a.hits.get("/submit", 0) == 0,
               {"caught": caught, "submit_hits": a.hits.get("/submit", 0)})

    for name, url in [("empty-userinfo", base_a.replace("http://", "http://@") + "/"),
                      ("empty-user-pass", base_a.replace("http://", "http://:@") + "/"),
                      ("nonempty-userinfo", base_a.replace("http://", "http://u:p@") + "/")]:
        A.CLIENT.count = 0
        caught = rejected(lambda u=url: A.http("GET", u))
        record("reject-" + name, caught and A.CLIENT.count == 0,
               {"caught": caught, "requests": A.CLIENT.count})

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

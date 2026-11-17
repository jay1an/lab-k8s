"""Tiny checked HTTP client: only registered origins, never follows redirects.

Management tokens must not be replayed to a redirect target. The handler refuses
every 3xx before urllib opens the next connection.
"""
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request


class Refused(RuntimeError):
    pass


def origin(url):
    if not isinstance(url, str) or not url:
        raise Refused("empty URL")
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https"):
        raise Refused("scheme not allowed")
    if "@" in u.netloc or u.username is not None or u.password is not None:
        raise Refused("userinfo not allowed")
    if not u.hostname:
        raise Refused("missing host")
    port = u.port or (443 if u.scheme == "https" else 80)
    return (u.scheme, u.hostname.lower(), port)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Refused(f"redirect refused: {origin(newurl)}")


class Client:
    def __init__(self, ca_file=None):
        self.allowed = set()
        # An explicit public CA is trusted in addition to the system store; TLS
        # verification is never disabled.
        self.context = ssl.create_default_context()
        if ca_file:
            self.context.load_verify_locations(cafile=str(ca_file))

    def allow(self, url):
        self.allowed.add(origin(url))

    def request(self, method, url, body=None, token=None, ctype=None, scheme="coder"):
        if origin(url) not in self.allowed:
            raise Refused("origin not registered")
        data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": ctype or "application/json"})
        if token:
            if scheme == "bearer":
                req.add_header("Authorization", "Bearer " + token)
            else:
                req.add_header("Coder-Session-Token", token)
        opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=self.context),
                                             urllib.request.ProxyHandler({}), NoRedirect())
        try:
            with opener.open(req, timeout=30) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode()
        except urllib.error.URLError as exc:
            raise Refused("request failed: " + str(exc.reason))

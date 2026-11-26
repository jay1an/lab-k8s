"""Operator-only helpers for the approved R22F pilot; importing does not mutate."""
import base64
import contextlib
import http.cookiejar
import importlib.util
import json
import os
from pathlib import Path
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[4]
BUNDLE = ROOT / "target/prepare-home-r22f"
BASE = "https://coder-candidate.lab.internal"
sys.path.insert(0, str(ROOT / "deploy/platform/longhorn"))
import publish_observers as kubeops
sys.path.insert(0, str(ROOT / "deploy/coder-candidate/platform/cpu-pilot"))
import trial_support
for key in ("NO_PROXY", "no_proxy"):
    trial_support.ops.ENV[key] = trial_support.ops.ENV.get(key, "") + ",lab-k8s-api"
spec = importlib.util.spec_from_file_location("r14_login", ROOT / "scripts/review/r14-retry-home.py")
login_helpers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(login_helpers)


class ApiError(RuntimeError):
    def __init__(self, method, path, status, body):
        self.status = status
        self.body = body
        super().__init__(f"{method} {urllib.parse.urlsplit(path).path}: HTTP {status}")


def private_write(path, obj):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(obj, f, indent=2)
        f.write("\n")
    path.chmod(0o600)


def save(name, value):
    private_write(BUNDLE / "evidence" / (name + ".json"), value)


def secret(namespace, name, key):
    raw = kubeops.kube(["-n", namespace, "get", "secret", name, "-o", "jsonpath={.data." + key + "}"])
    return base64.b64decode(raw.strip()).decode()


class Client:
    def __init__(self, origin, headers=None):
        self.origin = origin.rstrip("/")
        self.headers = headers or {}
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), trial_support.ops.NoRedirect())

    def call(self, method, path, body=None, expected=(200,), token=None, form=None):
        headers = {**self.headers}
        if token:
            headers["Coder-Session-Token"] = token
        if form is not None:
            data = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body).encode() if body is not None else None
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.origin + path, method=method, headers=headers, data=data)
        try:
            with self.opener.open(req, timeout=15) as r:
                status, raw, response_headers = r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            status, raw, response_headers = e.code, e.read(), dict(e.headers)
        if status not in expected:
            raise ApiError(method, path, status, raw)
        return (json.loads(raw) if raw else None), response_headers


class Browser:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        context = ssl.create_default_context(cafile=str(ROOT / "docs/coordination/executed/A1/candidate-ca.crt"))
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=context), urllib.request.HTTPCookieProcessor(self.jar),
            login_helpers.Redirect())
        self.me = None

    def request(self, method, url, body=None, form=False, expected=(200,), csrf=False):
        login_helpers.checked(url)
        headers = {}
        if method not in ("GET", "HEAD") and urllib.parse.urlsplit(url).netloc == urllib.parse.urlsplit(BASE).netloc:
            headers["Origin"] = BASE
            cookies = [c for c in self.jar if c.name == "csrf_token" and c.domain.lstrip(".") == "coder-candidate.lab.internal"]
            if cookies:
                headers["X-CSRF-Token"] = urllib.parse.unquote(cookies[0].value)
        if csrf:
            headers.update({"Origin": BASE, "X-Lab-CSRF": self.me["csrf_token"]})
        if form:
            data = urllib.parse.urlencode(body).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body).encode() if body is not None else None
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, method=method, headers=headers, data=data)
        try:
            with self.opener.open(req, timeout=20) as r:
                status, final, raw = r.status, r.geturl(), r.read()
        except urllib.error.HTTPError as e:
            status, final, raw = e.code, e.geturl(), e.read()
        if status not in expected:
            raise ApiError(method, url, status, raw)
        return status, final, raw

    def login(self, username, password, expected_id=None, admin=False):
        _, url, raw = self.request("GET", BASE + "/api/v2/users/oidc/callback?redirect=%2Flab%2F")
        form = login_helpers.LoginForm()
        form.feed(raw.decode())
        if not form.action:
            raise ValueError("official IdP login form was not returned")
        action = login_helpers.checked(urllib.parse.urljoin(url, form.action))
        if urllib.parse.urlsplit(action).hostname != "idp-candidate.lab.internal":
            raise ValueError("credentials must go to the IdP")
        self.request("POST", action, {**form.fields, "username": username, "password": password}, form=True)
        coder = self.api("GET", "/api/v2/users/me")
        me = self.api("GET", "/api/v2/lab/platform/me")
        if expected_id and coder["id"] != expected_id:
            raise ValueError("unexpected Coder account")
        if me["subject"]["coder_user_id"] != coder["id"] or me["subject"]["is_admin"] != admin:
            raise ValueError("Coder and Policy identity/role mismatch")
        self.me = me
        return coder, me

    def api(self, method, path, body=None, expected=(200,)):
        _, _, raw = self.request(method, BASE + path, body, expected=expected,
                                 csrf=method not in ("GET", "HEAD") and self.me is not None)
        return json.loads(raw) if raw else None

    def logout(self):
        try:
            self.request("POST", BASE + "/api/v2/users/logout", {}, expected=(200, 204, 401))
        finally:
            self.jar.clear()


@contextlib.contextmanager
def browser_for(account, admin=False):
    browser = Browser()
    try:
        browser.login(account["username"], account["password"], account.get("coder_user_id"), admin)
        yield browser
    finally:
        browser.logout()


def old_admin():
    accounts = json.loads((ROOT / "target/prepare-a1-68d115ec/private/browser-accounts.json").read_text())["accounts"]
    account = next(a for a in accounts if a["lab_admin"])
    return {**account, "coder_user_id": "913005cc-de2e-4ecc-a987-8dd770bcaf98"}


def internal_storage():
    svc = kubeops.get("service", "lab-policy-internal", "lab-policy")
    return Client("http://" + svc["spec"]["clusterIP"] + ":8100", {
        "Authorization": "Bearer " + secret("lab-policy", "lab-policy-tokens", "storage")})


def wait(fn, timeout=240):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = fn()
        if value:
            return value
        time.sleep(3)
    raise TimeoutError("phase not complete; preserve resources and inspect")

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


service_mod = load("service")
policy_mod = load("render_workspace_policy")
trust_mod = load("render_trust")
deploy_mod = load("render_deploy")


def selector_matches(selector, labels):
    match_labels = selector.get("matchLabels", {})
    if any(labels.get(k) != v for k, v in match_labels.items()):
        return False
    for expression in selector.get("matchExpressions", []):
        present = expression["key"] in labels
        if expression["operator"] == "Exists" and not present:
            return False
        if expression["operator"] == "DoesNotExist" and present:
            return False
    return True


class PolicyTests(unittest.TestCase):
    owner = "0a985f29-705f-46bb-bf6d-caf0e8915d62"
    workspace = "bed3deb4-e618-4b2b-86f4-5e4022e4d9aa"

    def test_workspace_policy_selects_only_the_exact_formal_workspace(self):
        policy = policy_mod.workspace_policy(self.owner, self.workspace)
        selector = policy["spec"]["podSelector"]
        formal = {"app": "coder-workspace", "lab.example/managed-by": "lab-runtime",
                  "lab.example/owner-id": self.owner, "lab.example/workspace-id": self.workspace}
        self.assertTrue(selector_matches(selector, formal))
        self.assertFalse(selector_matches(selector, {**formal, "lab.example/workspace-id": "11111111-1111-4111-8111-111111111111"}))
        self.assertFalse(selector_matches(selector, {**formal, "lab.example/owner-id": "22222222-2222-4222-8222-222222222222"}))
        self.assertFalse(selector_matches(selector, {"app": "lab-exchange-dav", "lab.example/storage-id": "x"}))
        self.assertFalse(selector_matches(selector, {"app": "coder-workspace", "lab.example/managed-by": "lab-runtime"}))
        self.assertFalse(selector_matches(selector, {"app": "coder-workspace", "lab.example/managed-by": "other",
                                                     "lab.example/owner-id": self.owner, "lab.example/workspace-id": self.workspace}))
        egress = policy["spec"]["egress"]
        self.assertEqual(len(egress), 1)
        target = egress[0]["to"][0]
        self.assertEqual(target["namespaceSelector"]["matchLabels"]["kubernetes.io/metadata.name"], "lab-python-index")
        self.assertEqual(target["podSelector"]["matchLabels"]["app"], "lab-python-index")
        self.assertEqual(egress[0]["ports"], [{"protocol": "TCP", "port": 8443}])
        self.assertNotIn("ipBlock", egress[0]["to"][0])

    def test_invalid_policy_inputs_and_withdrawal_name(self):
        with self.assertRaises(ValueError):
            policy_mod.workspace_policy("not-a-uuid", self.workspace)
        with self.assertRaises(ValueError):
            policy_mod.workspace_policy(self.owner, self.workspace, port=80)
        self.assertEqual(policy_mod.policy_name(self.workspace), "lab-pypi-" + self.workspace)
        result = subprocess.run([sys.executable, str(ROOT / "render_workspace_policy.py"),
                                 "--owner", self.owner, "--workspace", self.workspace, "--withdraw"],
                                text=True, capture_output=True, check=True)
        self.assertEqual(result.stdout.strip(),
                         f"kubectl -n coder-u-{self.owner} delete networkpolicy lab-pypi-{self.workspace}")

    def test_index_policy_selects_formal_workspace_but_not_dav_or_ordinary_pods(self):
        # Load the checked-in YAML without requiring PyYAML in the renderer path.
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is needed to inspect the checked-in policy YAML")
        docs = list(yaml.safe_load_all((ROOT / "networkpolicies.yaml").read_text()))
        policy = next(item for item in docs if item and item.get("metadata", {}).get("name") == "lab-python-index")
        ingress = policy["spec"]["ingress"][0]
        source = ingress["from"][0]
        self.assertTrue(selector_matches(source["namespaceSelector"], {"lab.example/managed-by": "lab-runtime"}))
        formal = {"app": "coder-workspace", "lab.example/managed-by": "lab-runtime",
                  "lab.example/owner-id": self.owner, "lab.example/workspace-id": self.workspace}
        self.assertTrue(selector_matches(source["podSelector"], formal))
        self.assertFalse(selector_matches(source["podSelector"], {"app": "lab-exchange-dav", "lab.example/managed-by": "lab-runtime"}))
        self.assertFalse(selector_matches(source["podSelector"], {"app": "coder-workspace", "lab.example/managed-by": "lab-runtime"}))
        self.assertEqual(ingress["ports"], [{"protocol": "TCP", "port": 8443}])
        # The index's only public egress is TCP/443 to its trusted upstream.
        public_rules = [rule for rule in policy["spec"]["egress"] if any("ipBlock" in peer for peer in rule["to"])]
        self.assertEqual(len(public_rules), 1)
        self.assertEqual(public_rules[0]["ports"], [{"protocol": "TCP", "port": 443}])

    def test_trust_configmap_contains_only_public_ca(self):
        with tempfile.TemporaryDirectory() as directory:
            ca = pathlib.Path(directory) / "ca.crt"
            ca.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n")
            config = trust_mod.render(str(ca), self.owner)
            self.assertEqual(config["kind"], "ConfigMap")
            self.assertEqual(config["metadata"]["namespace"], "coder-u-" + self.owner)
            self.assertIn("BEGIN CERTIFICATE", config["data"]["ca.crt"])
            self.assertNotIn("PRIVATE KEY", config["data"]["ca.crt"])


class FakeSource:
    def __init__(self, page):
        self.root = "https://packages.local/simple/"
        self.allowed_hosts = {"packages.local"}
        self.page = page
        self.calls = 0
        self.fail = False

    def fetch_page(self, url):
        self.calls += 1
        if self.fail:
            raise service_mod.ServiceError(502, "offline")
        return self.page, url


def page_links(versions):
    links = []
    for version in versions:
        filename = f"demo-{version}.tar.gz"
        href = "https://packages.local/files/" + filename + "#sha256=" + (version * 64)[:64]
        links.append(f'<a href="{href}">x</a>')
    return "".join(links).encode()


class ServiceUnitTests(unittest.TestCase):
    def test_project_normalization_and_untrusted_urls(self):
        self.assertEqual(service_mod.normalize_project("Foo_Bar.baz"), "foo-bar-baz")
        self.assertTrue(service_mod.valid_project("foo-bar"))
        self.assertFalse(service_mod.valid_project("foo/bar"))
        allowed = {"pypi.org", "files.pythonhosted.org"}
        self.assertTrue(service_mod.allowed_url("https://pypi.org/simple/", allowed))
        self.assertFalse(service_mod.allowed_url("http://pypi.org/simple/", allowed))
        self.assertFalse(service_mod.allowed_url("https://user:pass@pypi.org/simple/", allowed))
        self.assertFalse(service_mod.allowed_url("https://evil.example/simple/", allowed))
        self.assertEqual(service_mod.parse_sha256_fragment("sha256=" + "a" * 64), "a" * 64)
        self.assertIsNone(service_mod.parse_sha256_fragment("sha256=not-a-hash"))
        self.assertIsNone(service_mod.parse_sha256_fragment(""))
        with self.assertRaises(ValueError):
            service_mod.Upstream("http://pypi.org/simple/", {"pypi.org"}, None, 0, 0, 2, 1024)
        with self.assertRaises(ValueError):
            service_mod.Upstream("https://pypi.org/other/", {"pypi.org"}, None, 0, 0, 2, 1024)

    def test_link_rewriter_requires_hashes_and_trusted_hosts(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = service_mod.Cache(directory, 1024 * 1024)
            body = (
                '<a href="/packages/demo-1.0-py3-none-any.whl#sha256=' + 'a' * 64 + '" data-requires-python=">=3.8">good</a>'
                '<a href="/packages/no-hash.whl">no-hash</a>'
                '<a href="https://evil.example/x.whl#sha256=' + 'b' * 64 + '">evil</a>'
            )
            rewriter = service_mod.LinkRewriter("https://pypi.org/simple/demo/", "project",
                                                {"pypi.org", "files.pythonhosted.org"}, cache)
            rewriter.feed(body)
            rewriter.close()
            out = rewriter.document("demo").decode()
            self.assertIn("good", out)
            self.assertIn("data-requires-python", out)
            self.assertNotIn("no-hash", out)
            self.assertNotIn("evil", out)
            self.assertEqual(len(cache.urls), 1)

    def test_cache_capacity_evicts_lru_but_keeps_url_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = service_mod.Cache(directory, 20)
            cache.register_url("a" * 64, "https://pypi.org/packages/a.whl", "a.whl", "b" * 64)
            cache.put_bytes("page", b"12345", "page", "pages/p.html")
            cache.put_bytes("file:a", b"1234567890", "file", "files/a")
            cache.get_path("file:a")
            cache.put_bytes("file:b", b"abcdefghij", "file", "files/b")
            self.assertIsNone(cache.get_path("page"), "oldest page should have been evicted")
            self.assertIsNotNone(cache.get_path("file:a"))
            self.assertIsNotNone(cache.get_path("file:b"))
            cache.put_bytes("file:c", b"zyxwvutsrq", "file", "files/c")
            self.assertIsNone(cache.get_path("file:a"), "least-recently-used artifact should be evicted")
            self.assertIsNotNone(cache.get_path("file:c"))
            self.assertEqual(cache.urls["a" * 64]["filename"], "a.whl")

    def test_500_links_batch_metadata_write_and_warm_hit_no_write(self):
        with tempfile.TemporaryDirectory() as directory:
            source = FakeSource(page_links(["a"]))
            # Expand to 500 distinct trusted links, as in the central probe.
            source.page = "".join(
                f'<a href="https://packages.local/files/x-{i}.tar.gz#sha256={i:064x}">x</a>'
                for i in range(500)
            ).encode()
            cache = service_mod.Cache(directory, 10485760)
            service = service_mod.IndexService(source, cache)
            old = cache._write_json
            sizes = []
            def measure(path, value):
                old(path, value)
                if path == cache.urls_path:
                    sizes.append(path.stat().st_size)
            cache._write_json = measure
            service.simple_project("x")
            self.assertEqual(len(sizes), 1, "500 new links must be merged into one atomic write")
            self.assertLess(sum(sizes), 1024 * 1024)
            self.assertEqual(len(cache.urls), 500)
            self.assertEqual(source.calls, 1)
            sizes.clear()
            service.simple_project("x")
            self.assertEqual(sizes, [], "unchanged cached page rewrote URL metadata")
            self.assertEqual(source.calls, 1)
            self.assertEqual(len(cache.urls), 500)

    def test_page_refresh_adds_new_version_and_prunes_old_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            source = FakeSource(page_links(["a"]))
            cache = service_mod.Cache(directory, 10485760)
            service = service_mod.IndexService(source, cache, page_ttl=0.01)
            first = service.simple_project("demo")
            old_keys = set(cache.urls)
            self.assertEqual(len(old_keys), 1)
            time.sleep(0.02)
            source.page = page_links(["b"])
            second = service.simple_project("demo")
            self.assertIn(b"/files/", second)
            self.assertNotEqual(first, second)
            self.assertEqual(len(cache.urls), 1)
            self.assertTrue(old_keys.isdisjoint(set(cache.urls)), "old version URL metadata was not pruned")
            self.assertEqual(source.calls, 2)

    def test_stale_page_falls_back_to_verified_cache_when_upstream_is_offline(self):
        with tempfile.TemporaryDirectory() as directory:
            source = FakeSource(page_links(["a"]))
            cache = service_mod.Cache(directory, 10485760)
            service = service_mod.IndexService(source, cache, page_ttl=0)
            first = service.simple_project("demo")
            source.fail = True
            second = service.simple_project("demo")
            self.assertEqual(first, second)
            self.assertEqual(source.calls, 2)
            self.assertEqual(len(cache.urls), 1)

    def test_capacity_boundary_rejects_oversize_objects_and_keeps_under_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = service_mod.Cache(directory, 5)
            with self.assertRaises(service_mod.ServiceError) as caught:
                cache.put_bytes("page", b"123456", "page", "pages/p.html")
            self.assertEqual(caught.exception.status, 507)
            cache.put_bytes("page", b"12345", "page", "pages/p.html")
            self.assertIsNotNone(cache.get_path("page"))

    def test_concurrent_url_metadata_merge_is_atomic_and_lossless(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = service_mod.Cache(directory, 10485760)
            errors = []
            def add(index):
                try:
                    key = f"{index:064x}"
                    cache.register_urls({key: {"url": "https://pypi.org/files/" + key,
                                               "filename": "x.tar.gz", "sha256": key}}, project=f"p{index}")
                except Exception as exc:
                    errors.append(exc)
            threads = [threading.Thread(target=add, args=(i,)) for i in range(16)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(errors, [])
            self.assertEqual(len(cache.urls), 16)
            parsed = json.loads(cache.urls_path.read_text())
            self.assertEqual(len(parsed), 16)

    def test_render_deploy_requires_real_digests_and_no_placeholder(self):
        base = "sha256:" + "1" * 64
        app = "sha256:" + "2" * 64
        with tempfile.TemporaryDirectory() as directory:
            out = pathlib.Path(directory)
            deploy_mod.render(base, app, out)
            self.assertNotIn("REPLACE_WITH_VERIFIED_DIGEST", (out / "Dockerfile").read_text())
            self.assertNotIn("REPLACE_WITH_VERIFIED_DIGEST", (out / "manifests.yaml").read_text())
            self.assertIn(base, (out / "Dockerfile").read_text())
            self.assertIn(app, (out / "manifests.yaml").read_text())
            self.assertTrue((out / "networkpolicies.yaml").is_file())
            self.assertEqual((out / "service.py").read_bytes(), (ROOT / "service.py").read_bytes())
            with self.assertRaises(ValueError):
                deploy_mod.render("REPLACE_WITH_VERIFIED_DIGEST", app, out)
            with self.assertRaises(ValueError):
                deploy_mod.render(base, "sha256:" + "A" * 64, out)

    def test_render_build_only_then_deploy_uses_new_empty_directories(self):
        base = "sha256:" + "3" * 64
        app = "sha256:" + "4" * 64
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            build_out = root / "build"
            build = subprocess.run([sys.executable, str(ROOT / "render_deploy.py"),
                                    "--base-image-digest", base, "--output-dir", str(build_out)],
                                   text=True, capture_output=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            self.assertTrue((build_out / "Dockerfile").is_file())
            self.assertEqual((build_out / "service.py").read_bytes(), (ROOT / "service.py").read_bytes())
            self.assertIn("COPY service.py /app/service.py", (build_out / "Dockerfile").read_text())
            self.assertIn(base, (build_out / "Dockerfile").read_text())
            self.assertNotIn("REPLACE_WITH_VERIFIED_DIGEST", (build_out / "Dockerfile").read_text())
            context = json.loads((build_out / "build-context.json").read_text())
            self.assertEqual(context["mode"], "build")
            self.assertEqual(context["context"], ".")
            self.assertEqual(context["copy_sources"], ["service.py"])
            self.assertFalse(context["deployment_manifests"])
            self.assertFalse((build_out / "manifests.yaml").exists(), "build mode wrote a deployment manifest")
            self.assertFalse((build_out / "networkpolicies.yaml").exists(), "build mode wrote a deployment policy")

            # A deploy render uses a separate empty directory and both real digests.
            deploy_out = root / "deploy"
            deploy = subprocess.run([sys.executable, str(ROOT / "render_deploy.py"),
                                     "--base-image-digest", base, "--app-image-digest", app,
                                     "--output-dir", str(deploy_out)],
                                    text=True, capture_output=True)
            self.assertEqual(deploy.returncode, 0, deploy.stderr)
            self.assertTrue((deploy_out / "manifests.yaml").is_file())
            self.assertTrue((deploy_out / "networkpolicies.yaml").is_file())
            self.assertEqual((deploy_out / "service.py").read_bytes(), (ROOT / "service.py").read_bytes())
            self.assertIn(app, (deploy_out / "manifests.yaml").read_text())
            self.assertNotIn("REPLACE_WITH_VERIFIED_DIGEST", (deploy_out / "manifests.yaml").read_text())

        with tempfile.TemporaryDirectory() as directory:
            out = pathlib.Path(directory)
            missing = subprocess.run([sys.executable, str(ROOT / "render_deploy.py"),
                                      "--base-image-digest", base, "--output-dir", str(out)],
                                     text=True, capture_output=True)
            self.assertEqual(missing.returncode, 0, missing.stderr)
            self.assertFalse((out / "manifests.yaml").exists(), "only base digest must not produce deploy manifests")
            invalid_app = subprocess.run([sys.executable, str(ROOT / "render_deploy.py"),
                                          "--base-image-digest", base,
                                          "--app-image-digest", "REPLACE_WITH_VERIFIED_DIGEST",
                                          "--output-dir", str(out / "bad")],
                                         text=True, capture_output=True)
            self.assertNotEqual(invalid_app.returncode, 0)
            self.assertFalse((out / "bad" / "manifests.yaml").exists(), "invalid app digest produced deploy manifests")



def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def openssl(*args):
    subprocess.run(["openssl", *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def make_certificates(directory: pathlib.Path):
    ca_key, ca_crt = directory / "ca.key", directory / "ca.crt"
    key, csr, cert = directory / "server.key", directory / "server.csr", directory / "server.crt"
    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(ca_key),
            "-out", str(ca_crt), "-days", "2", "-subj", "/CN=lab-r53-test-ca")
    openssl("req", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(csr),
            "-subj", "/CN=localhost")
    ext = directory / "ext.cnf"
    ext.write_text("subjectAltName=DNS:localhost\nbasicConstraints=CA:FALSE\n")
    openssl("x509", "-req", "-in", str(csr), "-CA", str(ca_crt), "-CAkey", str(ca_key),
            "-CAcreateserial", "-out", str(cert), "-days", "2", "-extfile", str(ext))
    return ca_crt, cert, key


def wheel_bytes(name, version, package, requires=(), tag="py3-none-any", pure=True):
    directory = pathlib.Path(tempfile.mkdtemp(prefix="r53-wheel-"))
    try:
        dist = package + "-" + version + ".dist-info"
        files = {
            f"{package}/__init__.py": f"VALUE = {version!r}\n",
            f"{package}/payload.txt": f"{name} {version}\n",
            f"{dist}/METADATA": "\n".join([
                "Metadata-Version: 2.1",
                f"Name: {name}",
                f"Version: {version}",
                *[f"Requires-Dist: {req}" for req in requires],
                "Requires-Python: >=3.8",
            ]) + "\n",
            f"{dist}/WHEEL": "\n".join([
                "Wheel-Version: 1.0", "Generator: lab-r53-test", f"Root-Is-Purelib: {'true' if pure else 'false'}",
                f"Tag: {tag}",
            ]) + "\n",
        }
        record_lines = []
        for path, content in files.items():
            digest = base64.urlsafe_b64encode(hashlib.sha256(content.encode()).digest()).rstrip(b"=").decode()
            record_lines.append(f"{path},sha256={digest},{len(content.encode())}")
        record_lines.append(f"{dist}/RECORD,,")
        files[f"{dist}/RECORD"] = "\n".join(record_lines) + "\n"
        output = directory / f"{package}-{version}-{tag}.whl"
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            for path, content in files.items():
                archive.writestr(path, content)
        return output.read_bytes()
    finally:
        shutil.rmtree(directory)


class UpstreamServer:
    def __init__(self, cert, key, files, pages, fail_first=None, corrupt=(), redirects=None):
        self.cert, self.key = cert, key
        self.files = files
        self.pages = pages
        self.fail_first = dict(fail_first or {})
        self.corrupt = set(corrupt)
        self.redirects = dict(redirects or {})
        self.requests = []
        self.headers = []
        self.failures = {}
        self.lock = threading.Lock()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.port = self.httpd.server_address[1]
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def _handler(self):
        upstream = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                path = self.path.split("?", 1)[0]
                with upstream.lock:
                    upstream.requests.append(path)
                    upstream.headers.append(dict(self.headers))
                    upstream.failures[path] = upstream.failures.get(path, 0) + 1
                    fail = upstream.failures[path] <= upstream.fail_first.get(path, 0)
                if fail:
                    self.send_response(503)
                    self.end_headers()
                    return
                if path in upstream.redirects:
                    self.send_response(302)
                    self.send_header("Location", upstream.redirects[path])
                    self.end_headers()
                    return
                if path in upstream.pages:
                    body = upstream.pages[path].encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                filename = path.rsplit("/", 1)[-1]
                if path.startswith("/packages/") and filename in upstream.files:
                    body = upstream.files[filename]
                    if filename in upstream.corrupt:
                        body = body[:-1] + bytes([body[-1] ^ 1])
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(404)
                self.end_headers()

        return Handler

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


class EndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.python = os.environ.get("R53_PYTHON")
        candidates = [cls.python, sys.executable, shutil.which("python3")]
        cls.python = next((c for c in candidates if c and subprocess.run(
            [c, "-m", "pip", "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0), None)
        if not cls.python:
            raise unittest.SkipTest("set R53_PYTHON to a Python with pip/venv for the end-to-end test")
        if not shutil.which("openssl"):
            raise unittest.SkipTest("openssl is required to make local TLS test certificates")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r53-e2e-")
        self.dir = pathlib.Path(self.tmp.name)
        self.ca, self.cert, self.key = make_certificates(self.dir)
        self.pkg_wheel = wheel_bytes("demo-pkg", "1.0.0", "demo_pkg", requires=["demo-dep>=1.0"])
        self.pkg_old_platform = wheel_bytes("demo-pkg", "2.0.0", "demo_pkg", requires=[], tag="cp311-cp311-manylinux_2_28_x86_64", pure=False)
        self.dep_wheel = wheel_bytes("demo-dep", "1.0.0", "demo_dep")
        self.files = {
            "demo_pkg-1.0.0-py3-none-any.whl": self.pkg_wheel,
            "demo_pkg-2.0.0-cp311-cp311-manylinux_2_28_x86_64.whl": self.pkg_old_platform,
            "demo_dep-1.0.0-py3-none-any.whl": self.dep_wheel,
        }
        hashes = {name: hashlib.sha256(data).hexdigest() for name, data in self.files.items()}
        self.pages = {
            "/simple/": '<a href="/simple/demo-pkg/">demo-pkg</a><a href="/simple/demo-dep/">demo-dep</a>',
            "/simple/demo-pkg/": "".join([
                f'<a href="/packages/demo_pkg-1.0.0-py3-none-any.whl#sha256={hashes["demo_pkg-1.0.0-py3-none-any.whl"]}">demo_pkg-1.0.0-py3-none-any.whl</a>',
                f'<a href="/packages/demo_pkg-2.0.0-cp311-cp311-manylinux_2_28_x86_64.whl#sha256={hashes["demo_pkg-2.0.0-cp311-cp311-manylinux_2_28_x86_64.whl"]}">platform</a>',
            ]),
            "/simple/demo-dep/": f'<a href="/packages/demo_dep-1.0.0-py3-none-any.whl#sha256={hashes["demo_dep-1.0.0-py3-none-any.whl"]}">demo_dep-1.0.0-py3-none-any.whl</a>',
        }
        self.processes = []

    def tearDown(self):
        for proc in self.processes:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            for stream in (proc.stdout, proc.stderr):
                if stream:
                    stream.close()
        self.tmp.cleanup()

    def start_upstream(self, **kwargs):
        return UpstreamServer(self.cert, self.key, self.files, self.pages, **kwargs)

    def start_service(self, upstream_port, capacity=10 * 1024 * 1024, retries=3, retry_delay=0.02, allowed_extra=()):
        port = free_port()
        cache = self.dir / f"cache-{port}"
        cmd = [sys.executable, str(ROOT / "service.py"), "--listen", "127.0.0.1", "--port", str(port),
               "--tls-cert", str(self.cert), "--tls-key", str(self.key),
               "--upstream-root", f"https://localhost:{upstream_port}/simple/",
               "--upstream-ca", str(self.ca), "--cache-dir", str(cache),
               "--capacity-bytes", str(capacity), "--retries", str(retries), "--retry-delay", str(retry_delay)]
        for host in allowed_extra:
            cmd += ["--allowed-host", host]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.processes.append(proc)
        self.wait_health(port, proc)
        return proc, port

    def wait_health(self, port, proc):
        context = ssl.create_default_context(cafile=str(self.ca))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))
        deadline = time.time() + 10
        while time.time() < deadline:
            if proc.poll() is not None:
                raise AssertionError("index service exited: " + (proc.stderr.read() or ""))
            try:
                with opener.open(f"https://localhost:{port}/healthz", timeout=1) as response:
                    if response.status == 200:
                        return
            except Exception:
                time.sleep(0.05)
        raise AssertionError("index service did not become healthy")

    def https_get(self, url):
        context = ssl.create_default_context(cafile=str(self.ca))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))
        with opener.open(url, timeout=10) as response:
            return response.status, response.read()

    def pip_install(self, port, requirement, venv_name):
        venv = self.dir / venv_name
        subprocess.run([self.python, "-m", "venv", str(venv)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        env = os.environ.copy()
        for key in ("PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_CONFIG_FILE", "HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
            env.pop(key, None)
        env["NO_PROXY"] = "localhost,127.0.0.1"
        result = subprocess.run([
            str(venv / "bin" / "python"), "-m", "pip", "--isolated", "install", "--no-cache-dir",
            "--disable-pip-version-check", "--retries", "0", "--timeout", "15",
            "--index-url", f"https://localhost:{port}/simple/", "--cert", str(self.ca),
            "--only-binary=:all:", requirement,
        ], env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return venv, result

    def test_pip_resolution_cache_offline_retry_hash_and_clear_failure(self):
        upstream = self.start_upstream(fail_first={"/simple/demo-dep/": 1})
        try:
            _, port = self.start_service(upstream.port)
            venv, result = self.pip_install(port, "demo-pkg==1.0.0", "venv1")
            self.assertEqual(result.returncode, 0, result.stdout)
            subprocess.run([str(venv / "bin" / "python"), "-c",
                            "import demo_pkg, demo_dep; assert demo_pkg.VALUE == '1.0.0'; assert demo_dep.VALUE == '1.0.0'"], check=True)
            self.assertGreaterEqual(upstream.failures["/simple/demo-dep/"], 2, "retry was not exercised")
            requests_before = list(upstream.requests)
            for headers in upstream.headers:
                lowered = {k.lower(): v for k, v in headers.items()}
                self.assertNotIn("authorization", lowered)
                self.assertNotIn("cookie", lowered)
                self.assertNotIn("proxy-authorization", lowered)

            # Second fresh venv: the service cache must satisfy every request.
            _, result2 = self.pip_install(port, "demo-pkg==1.0.0", "venv2")
            self.assertEqual(result2.returncode, 0, result2.stdout)
            self.assertEqual(upstream.requests, requests_before, "repeat install went upstream")

            # Stop the trusted upstream. A new venv must still install from cache.
            upstream.stop()
            venv3, result3 = self.pip_install(port, "demo-pkg==1.0.0", "venv3")
            self.assertEqual(result3.returncode, 0, result3.stdout)
            subprocess.run([str(venv3 / "bin" / "python"), "-c",
                            "import demo_pkg, demo_dep; assert demo_pkg.VALUE == '1.0.0'"], check=True)
            # An uncached project now fails clearly, not with a hang or a fabricated page.
            _, failed = self.pip_install(port, "uncached-package==1.0.0", "venv4")
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("Could not find a version", failed.stdout)
        finally:
            if upstream.thread.is_alive():
                upstream.stop()

    def test_platform_match_version_pin_and_require_hashes(self):
        upstream = self.start_upstream()
        try:
            _, port = self.start_service(upstream.port)
            # The cp311-only 2.0 wheel must be ignored by the available Python.
            venv, result = self.pip_install(port, "demo-pkg==1.0.0", "venv-pin")
            self.assertEqual(result.returncode, 0, result.stdout)
            details = subprocess.run([str(venv / "bin" / "python"), "-c",
                                      "import demo_pkg; print(demo_pkg.__file__)"], text=True, capture_output=True, check=True)
            self.assertIn("demo_pkg", details.stdout)
            # py3.13 must not select the cp311 platform artifact when unpinned.
            _, result_any = self.pip_install(port, "demo-pkg", "venv-any")
            self.assertEqual(result_any.returncode, 0, result_any.stdout)
            # Hash-pinned requirements exercise the service's sha256 fragments.
            hashes = {name: hashlib.sha256(data).hexdigest() for name, data in self.files.items()}
            requirements = self.dir / "requirements.txt"
            requirements.write_text(
                f"demo-pkg==1.0.0 --hash=sha256:{hashes['demo_pkg-1.0.0-py3-none-any.whl']}\n"
                f"demo-dep==1.0.0 --hash=sha256:{hashes['demo_dep-1.0.0-py3-none-any.whl']}\n")
            venv_hash = self.dir / "venv-hash"
            subprocess.run([self.python, "-m", "venv", str(venv_hash)], check=True, stdout=subprocess.DEVNULL)
            env = os.environ.copy()
            for key in ("PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_CONFIG_FILE", "HTTP_PROXY", "HTTPS_PROXY"):
                env.pop(key, None)
            result_hash = subprocess.run([
                str(venv_hash / "bin" / "python"), "-m", "pip", "--isolated", "install", "--no-cache-dir",
                "--disable-pip-version-check", "--retries", "0", "--index-url", f"https://localhost:{port}/simple/",
                "--cert", str(self.ca), "--only-binary=:all:", "--require-hashes", "-r", str(requirements),
            ], env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            self.assertEqual(result_hash.returncode, 0, result_hash.stdout)
        finally:
            upstream.stop()

    def test_corrupt_artifact_is_rejected_and_not_cached(self):
        upstream = self.start_upstream(corrupt={"demo_dep-1.0.0-py3-none-any.whl"})
        try:
            _, port = self.start_service(upstream.port)
            _, page = self.https_get(f"https://localhost:{port}/simple/demo-dep/")
            match = re.search(rb'href="(/files/[^"#]+)', page)
            self.assertIsNotNone(match)
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.https_get(f"https://localhost:{port}" + match.group(1).decode())
            self.assertEqual(caught.exception.code, 502)
            self.assertIn("sha256", caught.exception.read().decode())
            upstream.corrupt.clear()
            _, good = self.https_get(f"https://localhost:{port}" + match.group(1).decode())
            self.assertEqual(good, self.dep_wheel)
        finally:
            upstream.stop()

    def test_concurrent_same_artifact_fetches_once(self):
        upstream = self.start_upstream()
        try:
            _, port = self.start_service(upstream.port)
            _, page = self.https_get(f"https://localhost:{port}/simple/demo-dep/")
            match = re.search(rb'href="(/files/[^"#]+)', page)
            self.assertIsNotNone(match)
            url = f"https://localhost:{port}" + match.group(1).decode()
            errors = []
            def get():
                try:
                    self.https_get(url)
                except Exception as exc:
                    errors.append(exc)
            threads = [threading.Thread(target=get) for _ in range(6)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(errors, [])
            self.assertEqual(upstream.failures.get("/packages/demo_dep-1.0.0-py3-none-any.whl"), 1)
        finally:
            upstream.stop()

    def test_untrusted_redirect_from_upstream_is_rejected(self):
        upstream = self.start_upstream(redirects={"/simple/demo-dep/": "https://evil.example/simple/"})
        try:
            _, port = self.start_service(upstream.port)
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.https_get(f"https://localhost:{port}/simple/demo-dep/")
            self.assertEqual(caught.exception.code, 502)
            self.assertIn("trusted HTTPS source", caught.exception.read().decode())
        finally:
            upstream.stop()

    def test_upstream_tls_is_verified_and_untrusted_redirect_is_rejected(self):
        upstream = self.start_upstream()
        try:
            # Without the test CA the self-signed upstream must not be trusted.
            with self.assertRaises(service_mod.ServiceError):
                service_mod.Upstream(f"https://localhost:{upstream.port}/simple/", {f"localhost:{upstream.port}"},
                                     None, 0, 0, 2, 1024).fetch_page(f"https://localhost:{upstream.port}/simple/")
            # A redirect to an unapproved HTTPS host is rejected before fetch.
            handler = service_mod.SafeRedirectHandler({"localhost:" + str(upstream.port)})
            request = urllib.request.Request(f"https://localhost:{upstream.port}/simple/")
            with self.assertRaises(service_mod.ServiceError):
                handler.redirect_request(request, None, 302, "Found", {}, "https://evil.example/")
        finally:
            upstream.stop()


if __name__ == "__main__":
    unittest.main()

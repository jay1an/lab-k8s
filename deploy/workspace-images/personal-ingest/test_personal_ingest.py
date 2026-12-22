from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import pathlib
import shutil
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import imagecheck
import registry
import sample_image
import service as service_module

ROOT = pathlib.Path(__file__).resolve().parent
WRITE = "r57-write-token-7f9a"
READ = "r57-read-token-3c2d"
OWNER_A = "11111111-1111-4111-8111-111111111111"
OWNER_B = "22222222-2222-4222-8222-222222222222"
OBJECT = "33333333-3333-4333-8333-333333333333"
OBJECT2 = "44444444-4444-4444-8444-444444444444"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def openssl(*args):
    subprocess.run(["openssl", *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def certificates(directory: pathlib.Path):
    ca_key, ca_crt = directory / "ca.key", directory / "ca.crt"
    key, csr, cert = directory / "server.key", directory / "server.csr", directory / "server.crt"
    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(ca_key),
            "-out", str(ca_crt), "-days", "2", "-subj", "/CN=r57-test-ca")
    openssl("req", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(csr),
            "-subj", "/CN=localhost")
    ext = directory / "ext.cnf"
    ext.write_text("subjectAltName=DNS:localhost\nbasicConstraints=CA:FALSE\n")
    openssl("x509", "-req", "-in", str(csr), "-CA", str(ca_crt), "-CAkey", str(ca_key),
            "-CAcreateserial", "-out", str(cert), "-days", "2", "-extfile", str(ext))
    return ca_crt, cert, key


def write_tokens(directory: pathlib.Path):
    write = directory / "write.token"
    read = directory / "read.token"
    write.write_text(WRITE)
    read.write_text(READ)
    write.chmod(0o600)
    read.chmod(0o600)
    return write, read


def http(port: int, method: str, path: str, body=None, token: str | None = WRITE,
         headers: dict | None = None, timeout: float = 30):
    request_headers = {}
    if token:
        request_headers["Authorization"] = "Bearer " + token
    request_headers.update(headers or {})
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method=method,
                                     headers=request_headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def json_body(data: bytes):
    return json.loads(data)


def wait_final(port: int, object_id: str, timeout: float = 15):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        status, body = http(port, "GET", f"/v1/artifacts/{object_id}")
        if status == 200:
            last = json_body(body)
            if last.get("status") in ("verified", "failed", "revoked"):
                return last
        time.sleep(0.02)
    raise AssertionError(f"object {object_id} did not finish: {last}")


class ServiceProcess:
    def __init__(self, directory: pathlib.Path, *extra: str, tokens=None):
        self.directory = directory
        self.port = free_port()
        write, read = tokens or write_tokens(directory)
        self.cmd = [
            sys.executable, str(ROOT / "service.py"), "--listen", "127.0.0.1", "--port", str(self.port),
            "--storage-dir", str(directory / "storage"),
            "--write-token-file", str(write), "--read-token-file", str(read),
            *extra,
        ]
        self.proc = subprocess.Popen(self.cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        deadline = time.time() + 15
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise AssertionError("service exited: " + (self.proc.stderr.read() or ""))
            try:
                status, _ = http(self.port, "GET", "/healthz", token=None, timeout=1)
                if status == 200:
                    return
            except Exception:
                time.sleep(0.05)
        self.stop()
        raise AssertionError("service did not become healthy")

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.proc.stderr:
            self.proc.stderr.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stop()


def upload(port: int, object_id: str, owner: str, data: bytes, *, source: str = "upload",
           reference: str | None = None):
    body = {"owner_id": owner, "pool": "cpu", "source": source,
            "size_bytes": len(data) if source == "upload" else None}
    if reference is not None:
        body["reference"] = reference
    if source == "upload":
        body.pop("reference", None)
    status, created = http(port, "PUT", f"/v1/artifacts/{object_id}",
                           json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    if status not in (200, 201):
        return status, json_body(created)
    if source == "registry":
        return status, json_body(created)
    for offset in range(0, len(data), 8 * 1024 * 1024):
        chunk = data[offset:offset + 8 * 1024 * 1024]
        status, response = http(port, "PUT", f"/v1/artifacts/{object_id}/chunks?offset={offset}", chunk,
                                headers={"X-Chunk-SHA256": hashlib.sha256(chunk).hexdigest(),
                                         "Content-Type": "application/octet-stream"})
        if status != 200:
            return status, json_body(response)
    return status, json_body(response)


class ImageValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r57-img-")
        self.dir = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def validate(self, path):
        work = self.dir / "work"
        return imagecheck.validate_and_normalize_archive(path, work, imagecheck.Limits())

    def test_oci_and_docker_same_canonical_digest_and_compressed_layer(self):
        oci = self.dir / "oci.tar"
        docker = self.dir / "docker.tar"
        oci_digest = sample_image.write_oci(oci)
        docker_digest = sample_image.write_docker_save(docker)
        self.assertEqual(oci_digest, docker_digest)
        self.assertEqual(self.validate(oci).digest, oci_digest)
        self.assertEqual(self.validate(docker).digest, oci_digest)
        compressed = self.dir / "compressed.tar"
        digest = sample_image.write_oci(compressed, compress=True)
        result = self.validate(compressed)
        self.assertEqual(result.digest, digest)
        self.assertTrue(all(check["ok"] for check in result.checks))

    def test_rejects_bad_arch_architecture_user_sensitive_and_missing_shell(self):
        def archive(name, config, layer):
            path = self.dir / f"{name}.tar"
            imagecheck.make_oci_archive(path, config, [("layer", layer)])
            return path
        layer = sample_image.layer_tar()
        config = sample_image.image_config([layer], architecture="arm64")
        with self.assertRaisesRegex(imagecheck.ImageError, "linux/amd64"):
            self.validate(archive("arch", config, layer))
        config = sample_image.image_config([layer], user="0:0")
        with self.assertRaisesRegex(imagecheck.ImageError, "non-root"):
            self.validate(archive("root", config, layer))
        config = sample_image.image_config([layer], env=["AWS_SECRET_ACCESS_KEY=secret"])
        with self.assertRaisesRegex(imagecheck.ImageError, "sensitive"):
            self.validate(archive("secret", config, layer))
        missing = sample_image.layer_tar(include_shell=False)
        config = sample_image.image_config([missing])
        with self.assertRaisesRegex(imagecheck.ImageError, "required file"):
            self.validate(archive("noshell", config, missing))

    def test_samples_and_deployment_render_parse(self):
        examples = json.loads((ROOT / "samples" / "internal-api.json").read_text())
        self.assertTrue(examples["examples"])
        self.assertIn("chunk_hashes", json.dumps(examples))
        try:
            import yaml
        except ImportError:
            yaml = None
        if yaml is not None:
            docs = list(yaml.safe_load_all((ROOT / "manifests.yaml").read_text()))
            self.assertEqual([doc["kind"] for doc in docs if doc],
                             ["Namespace", "ServiceAccount", "PersistentVolumeClaim", "Deployment", "Service"])
            policies = list(yaml.safe_load_all((ROOT / "networkpolicy.yaml").read_text()))
            self.assertEqual(len([doc for doc in policies if doc]), 2)
        import render_deploy
        with tempfile.TemporaryDirectory() as output:
            out = pathlib.Path(output)
            render_deploy.render("sha256:" + "a" * 64, "sha256:" + "b" * 64, out)
            self.assertNotIn("REPLACE_WITH_VERIFIED_DIGEST", (out / "manifests.yaml").read_text())
            self.assertTrue((out / "service.py").is_file())

    def test_image_root_relative_absolute_hardlink_and_merged_usr_across_layers(self):
        def layer(members):
            out = io.BytesIO()
            with tarfile.open(fileobj=out, mode="w") as archive:
                for name, kind, value in members:
                    if kind == "file":
                        sample_image._tar_add(archive, name, value, 0o755)
                    else:
                        info = tarfile.TarInfo(name)
                        info.type = tarfile.SYMTYPE if kind == "sym" else tarfile.LNKTYPE
                        info.linkname = value
                        archive.addfile(info)
            return out.getvalue()

        def archive(name, layers):
            config = sample_image.image_config(layers)
            path = self.dir / f"{name}.tar"
            imagecheck.make_oci_archive(path, config, [(f"layer-{i}", layer_bytes) for i, layer_bytes in enumerate(layers)])
            return path

        merged = layer([("bin", "sym", "usr/bin"), ("usr/bin/dash", "file", b"#!/bin/sh\n"),
                        ("usr/bin/sh", "sym", "dash")])
        relative = layer([("bin/sh", "file", b"#!/bin/sh\n"), ("usr/lib/os-release", "file", b"id=lab\n"),
                          ("etc/os-release", "sym", "../usr/lib/os-release")])
        hardlinked = layer([("bin/sh", "file", b"#!/bin/sh\n"), ("usr/bin/tool", "file", b"tool"),
                            ("usr/bin/tool2", "lnk", "usr/bin/tool")])
        absolute = layer([("usr/bin/dash", "file", b"#!/bin/sh\n"), ("bin/sh", "sym", "/usr/bin/dash")])
        for name, layer_bytes in (("merged", merged), ("relative", relative), ("hard", hardlinked), ("absolute", absolute)):
            self.assertIsNotNone(self.validate(archive(name, [layer_bytes])), name)
        # Upper layer supplies a link target and a whiteout removes an old path.
        lower = layer([("bin", "sym", "usr/bin"), ("usr/bin/noop", "file", b"x")])
        upper = layer([("usr/bin/sh", "file", b"#!/bin/sh\n"), ("usr/bin/.wh.noop", "file", b"")])
        self.assertIsNotNone(self.validate(archive("cross-layer", [lower, upper])))
        removed = layer([("bin/sh", "file", b"#!/bin/sh\n"), ("bin/.wh.sh", "file", b"")])
        with self.assertRaisesRegex(imagecheck.ImageError, "required file"):
            self.validate(archive("whiteout-shell", [removed]))

        cyclic = layer([("bin/sh", "sym", "/usr/bin/sh"), ("usr/bin/sh", "sym", "/bin/sh")])
        with self.assertRaisesRegex(imagecheck.ImageError, "cycle"):
            self.validate(archive("cycle", [cyclic]))
        escaping_hardlink = layer([("bin/sh", "file", b"#!/bin/sh\n"), ("escape", "lnk", "../../outside")])
        with self.assertRaisesRegex(imagecheck.ImageError, "dangerous hard link"):
            self.validate(archive("hard-escape", [escaping_hardlink]))

        # Outer packaging links are rejected even if the inner image is valid.
        outer = self.dir / "outer-link.tar"
        with tarfile.open(outer, "w") as archive_file:
            sample_image._tar_add(archive_file, "oci-layout", b'{"imageLayoutVersion":"1.0.0"}')
            info = tarfile.TarInfo("evil")
            info.type = tarfile.SYMTYPE
            info.linkname = "outside"
            archive_file.addfile(info)
        with self.assertRaisesRegex(imagecheck.ImageError, "unsafe link"):
            self.validate(outer)

    def test_rejects_unpacked_resource_limit(self):
        path = self.dir / "big-layer.tar"
        sample_image.write_oci(path, padding=4096)
        with self.assertRaisesRegex(imagecheck.ImageError, "resource limit"):
            imagecheck.validate_and_normalize_archive(path, self.dir / "work2",
                                                      imagecheck.Limits(max_layer_bytes=1024, max_unpacked_bytes=1024))

    def test_rejects_path_escape_dangerous_link_special_device_and_ambiguous_archive(self):
        def layer_with(build):
            out = io.BytesIO()
            with tarfile.open(fileobj=out, mode="w") as archive:
                sample_image._tar_add(archive, "bin/sh", b"#!/bin/sh\n", 0o755)
                build(archive)
            return out.getvalue()

        def add_member(archive, name, kind=tarfile.REGTYPE, link=""):
            info = tarfile.TarInfo(name)
            info.type = kind
            info.linkname = link
            info.size = 0
            archive.addfile(info)

        cases = [
            ("traversal", lambda a: add_member(a, "../evil")),
            ("symlink", lambda a: add_member(a, "escape", tarfile.SYMTYPE, "../../etc/passwd")),
            ("device", lambda a: add_member(a, "dev/null", tarfile.CHRTYPE)),
        ]
        for name, build in cases:
            layer = layer_with(build)
            config = sample_image.image_config([layer])
            path = self.dir / f"{name}.tar"
            imagecheck.make_oci_archive(path, config, [("layer", layer)])
            with self.assertRaises(imagecheck.ImageError):
                self.validate(path)
        layer = sample_image.layer_tar()
        config = sample_image.image_config([layer])
        config["rootfs"]["diff_ids"] = ["sha256:" + "0" * 64]
        diff_path = self.dir / "baddiff.tar"
        imagecheck.make_oci_archive(diff_path, config, [("layer", layer)])
        with self.assertRaisesRegex(imagecheck.ImageError, "diff id"):
            self.validate(diff_path)
        config = sample_image.image_config([layer])
        ambiguous = self.dir / "ambiguous.tar"
        with tarfile.open(ambiguous, "w") as archive:
            sample_image._tar_add(archive, "oci-layout", b'{"imageLayoutVersion":"1.0.0"}')
            sample_image._tar_add(archive, "index.json", b"{}")
            sample_image._tar_add(archive, "manifest.json", b"[]")
        with self.assertRaisesRegex(imagecheck.ImageError, "ambiguous"):
            self.validate(ambiguous)


class RegistryServer:
    def __init__(self, cert, key, manifest, blobs, *, tag="latest", repository="test/app"):
        self.cert, self.key = cert, key
        self.manifest = manifest
        self.blobs = blobs
        self.tag = tag
        self.repository = repository
        self.manifests = {"sha256:" + hashlib.sha256(manifest).hexdigest(): manifest}
        self.tags = {tag: manifest}
        self.requests = []
        self.fail_blobs_once = set()
        self.status_override = {}
        self.delay_blobs = 0.0
        self.lock = threading.Lock()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.port = self.httpd.server_address[1]
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def _handler(self):
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                path = self.path.split("?", 1)[0]
                with owner.lock:
                    owner.requests.append((path, dict(self.headers)))
                if "/manifests/" in path:
                    wanted = path.rsplit("/manifests/", 1)[1]
                    with owner.lock:
                        body = owner.tags.get(wanted) if wanted == owner.tag else owner.manifests.get(wanted, b"")
                    if not body:
                        self.send_response(404)
                        self.end_headers()
                        return
                    media = json.loads(body).get("mediaType", imagecheck.OCI_MANIFEST)
                    self.send_response(200)
                    self.send_header("Content-Type", media)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    try:
                        self.wfile.write(body)
                    except OSError:
                        pass
                    return
                if "/blobs/" in path:
                    if owner.delay_blobs:
                        time.sleep(owner.delay_blobs)
                    digest = path.rsplit("/blobs/", 1)[1]
                    with owner.lock:
                        fail = digest in owner.fail_blobs_once
                        if fail:
                            owner.fail_blobs_once.remove(digest)
                    if fail:
                        self.send_response(500)
                        self.end_headers()
                        return
                    body = owner.blobs.get(digest)
                    if body is None:
                        self.send_response(404)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    try:
                        self.wfile.write(body)
                    except OSError:
                        pass
                    return
                self.send_response(404)
                self.end_headers()

        return Handler

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


def registry_fixture(*, shell=True, sensitive=False, padding=0):
    layer = sample_image.layer_tar(include_shell=shell, padding=padding)
    config = sample_image.image_config([layer], env=["AWS_SECRET_ACCESS_KEY=x"] if sensitive else None)
    config_bytes = json.dumps(config, separators=(",", ":"), sort_keys=True).encode()
    layer_digest = "sha256:" + hashlib.sha256(layer).hexdigest()
    config_digest = "sha256:" + hashlib.sha256(config_bytes).hexdigest()
    manifest = {
        "schemaVersion": 2,
        "mediaType": imagecheck.OCI_MANIFEST,
        "config": {"mediaType": imagecheck.OCI_CONFIG, "digest": config_digest, "size": len(config_bytes)},
        "layers": [{"mediaType": imagecheck.OCI_LAYER_TAR, "digest": layer_digest, "size": len(layer)}],
    }
    manifest_bytes = json.dumps(manifest, separators=(",", ":"), sort_keys=True).encode()
    return manifest_bytes, {config_digest: config_bytes, layer_digest: layer}


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r57-http-")
        self.dir = pathlib.Path(self.tmp.name)
        tokens = write_tokens(self.dir)
        self.tokens = tokens
        self.small = self.dir / "small.tar"
        self.small_digest = sample_image.write_oci(self.small)
        self.large = self.dir / "large.tar"
        self.large_digest = sample_image.write_oci(self.large, padding=8 * 1024 * 1024 + 4096)
        self.service = ServiceProcess(self.dir, tokens=tokens)

    def tearDown(self):
        self.service.stop()
        self.tmp.cleanup()

    def test_auth_owner_fixed_idempotent_and_chunk_hash_conflict(self):
        status, _ = http(self.service.port, "GET", f"/v1/artifacts/{OBJECT}", token=None)
        self.assertEqual(status, 401)
        status, _ = http(self.service.port, "GET", f"/v1/artifacts/{OBJECT}", token=READ)
        self.assertEqual(status, 403)
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{OBJECT}",
                         json.dumps({"owner_id": OWNER_A, "pool": "cpu", "source": "upload", "size_bytes": 10}).encode(),
                         token=READ, headers={"Content-Type": "application/json"})
        self.assertEqual(status, 403)
        data = self.small.read_bytes()
        status, created = http(self.service.port, "PUT", f"/v1/artifacts/{OBJECT}",
                               json.dumps({"owner_id": OWNER_A, "pool": "cpu", "source": "upload",
                                           "size_bytes": len(data)}).encode(),
                               headers={"Content-Type": "application/json"})
        self.assertEqual(status, 201)
        self.assertEqual(json.loads(created)["status"], "uploading")
        same = {"owner_id": OWNER_A, "pool": "cpu", "source": "upload", "size_bytes": len(data)}
        status, body = http(self.service.port, "PUT", f"/v1/artifacts/{OBJECT}", json.dumps(same).encode(),
                            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        changed = {"owner_id": OWNER_B, "pool": "cpu", "source": "upload", "size_bytes": len(data)}
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{OBJECT}", json.dumps(changed).encode(),
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 409)
        status, body = http(self.service.port, "GET", f"/v1/artifacts/{OBJECT}")
        self.assertEqual(status, 200)
        self.assertEqual(json_body(body)["status"], "uploading")
        # Wrong header hash and an out-of-order chunk never advance state.
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{OBJECT}/chunks?offset=0", data,
                         headers={"X-Chunk-SHA256": "0" * 64, "Content-Type": "application/octet-stream"})
        self.assertEqual(status, 400)
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{OBJECT}/chunks?offset=7", data,
                         headers={"X-Chunk-SHA256": hashlib.sha256(data).hexdigest()})
        self.assertEqual(status, 409)
        status, body = http(self.service.port, "POST", f"/v1/artifacts/{OBJECT}/complete", b"{}",
                            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 409)  # object still has no accepted chunk

    def test_large_upload_resume_restart_duplicate_complete_and_revoke(self):
        data = self.large.read_bytes()
        self.assertGreater(len(data), 8 * 1024 * 1024)
        object_id = OBJECT
        status, created = http(service_port := self.service.port, "PUT", f"/v1/artifacts/{object_id}",
                               json.dumps({"owner_id": OWNER_A, "pool": "cpu", "source": "upload",
                                           "size_bytes": len(data)}).encode(),
                               headers={"Content-Type": "application/json"})
        self.assertEqual(status, 201)
        first = data[:8 * 1024 * 1024]
        status, body = http(service_port, "PUT", f"/v1/artifacts/{object_id}/chunks?offset=0", first,
                            headers={"X-Chunk-SHA256": hashlib.sha256(first).hexdigest()})
        self.assertEqual(status, 200)
        self.assertEqual(json_body(body)["offset"], len(first))
        status, body = http(service_port, "PUT", f"/v1/artifacts/{object_id}/chunks?offset=0", first,
                            headers={"X-Chunk-SHA256": hashlib.sha256(first).hexdigest()})
        self.assertEqual(status, 200)
        self.assertEqual(json_body(body)["offset"], len(first))
        status, body = http(service_port, "GET", f"/v1/artifacts/{object_id}")
        self.assertEqual(json_body(body)["chunk_hashes"], [hashlib.sha256(first).hexdigest()])
        self.service.stop()
        self.service = ServiceProcess(self.dir, tokens=self.tokens)
        service_port = self.service.port
        status, body = http(service_port, "GET", f"/v1/artifacts/{object_id}")
        self.assertEqual(json_body(body)["offset"], len(first))
        tail = data[len(first):]
        status, body = http(service_port, "PUT", f"/v1/artifacts/{object_id}/chunks?offset={len(first)}", tail,
                            headers={"X-Chunk-SHA256": hashlib.sha256(tail).hexdigest()})
        self.assertEqual(status, 200)
        status, body = http(service_port, "POST", f"/v1/artifacts/{object_id}/complete", b"{}",
                            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertEqual(json_body(body)["status"], "checking")
        item = wait_final(service_port, object_id)
        self.assertEqual(item["status"], "verified")
        self.assertEqual(item["digest"], self.large_digest)
        status, body2 = http(service_port, "POST", f"/v1/artifacts/{object_id}/complete", b"{}",
                             headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertEqual(json_body(body2)["digest"], item["digest"])
        status, bytes_out = http(service_port, "GET",
                                 f"/v1/artifacts/{object_id}/content?digest={item['digest']}", token=READ)
        self.assertEqual(status, 200)
        self.assertTrue(bytes_out.startswith(b"oci-layout"))
        check_path = self.dir / "downloaded.oci.tar"
        check_path.write_bytes(bytes_out)
        self.assertEqual(imagecheck.validate_and_normalize_archive(
            check_path, self.dir / "check-work", imagecheck.Limits()).digest, item["digest"])
        # The object-scoped content route is also read-only and digest checked.
        status, bytes_out2 = http(service_port, "GET",
                                  f"/v1/artifacts/{object_id}/content?digest={item['digest']}", token=READ)
        self.assertEqual(status, 200)
        self.assertEqual(bytes_out2, bytes_out)
        status, _ = http(service_port, "GET", f"/v1/artifacts/content?digest={item['digest']}", token=READ)
        self.assertNotEqual(status, 200, "digest-only content path must not exist")
        status, _ = http(service_port, "GET", f"/v1/artifacts/content?digest={item['digest']}", token=WRITE)
        self.assertNotEqual(status, 200)
        status, _ = http(service_port, "POST", f"/v1/artifacts/{object_id}/retry", b"{}",
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 409)
        status, body = http(service_port, "POST", f"/v1/artifacts/{object_id}/revoke", b"{}",
                            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertEqual(json_body(body)["status"], "revoked")
        status, _ = http(service_port, "GET",
                         f"/v1/artifacts/{object_id}/content?digest={item['digest']}", token=READ)
        self.assertEqual(status, 404)
        status, _ = http(service_port, "PUT", f"/v1/artifacts/{object_id}/chunks?offset=0", first,
                         headers={"X-Chunk-SHA256": hashlib.sha256(first).hexdigest()})
        self.assertEqual(status, 409)
        status, _ = http(service_port, "GET",
                         f"/v1/artifacts/{object_id}/content?digest={item['digest']}", token=WRITE)
        self.assertEqual(status, 403)

    def test_shared_digest_is_reclaimed_only_after_all_verified_references_are_revoked(self):
        data = self.small.read_bytes()
        for object_id, owner in ((OBJECT, OWNER_A), (OBJECT2, OWNER_B)):
            status, item = upload(self.service.port, object_id, owner, data)
            self.assertIn(status, (200, 201))
            status, body = http(self.service.port, "POST", f"/v1/artifacts/{object_id}/complete", b"{}",
                                headers={"Content-Type": "application/json"})
            self.assertEqual(status, 200)
            finished = wait_final(self.service.port, object_id)
            self.assertEqual(finished["status"], "verified")
            self.assertEqual(finished["digest"], self.small_digest)
        status, _ = http(self.service.port, "POST", f"/v1/artifacts/{OBJECT}/revoke", b"{}",
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        status, _ = http(self.service.port, "GET",
                         f"/v1/artifacts/{OBJECT}/content?digest={self.small_digest}", token=READ)
        self.assertEqual(status, 404, "revoked object ID must not remain readable")
        status, _ = http(self.service.port, "GET",
                         f"/v1/artifacts/{OBJECT2}/content?digest={self.small_digest}", token=READ)
        self.assertEqual(status, 200, "shared content must remain for the other verified object")
        status, _ = http(self.service.port, "POST", f"/v1/artifacts/{OBJECT2}/revoke", b"{}",
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        for object_id in (OBJECT, OBJECT2):
            status, _ = http(self.service.port, "GET",
                             f"/v1/artifacts/{object_id}/content?digest={self.small_digest}", token=READ)
            self.assertEqual(status, 404)

    def test_two_owner_quota_and_near_quota_put_replay(self):
        size = len(self.small.read_bytes())
        self.service.stop()
        self.service = ServiceProcess(self.dir, "--max-owner-bytes", str(size), tokens=self.tokens)
        object_a = "66666666-6666-4666-8666-666666666666"
        object_a2 = "77777777-7777-4777-8777-777777777777"
        object_b = "88888888-8888-4888-8888-888888888888"
        body = json.dumps({"owner_id": OWNER_A, "pool": "cpu", "source": "upload", "size_bytes": size}).encode()
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{object_a}", body,
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 201)
        # An idempotent replay at the owner limit must not reserve the same bytes twice.
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{object_a}", body,
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{object_a2}", body,
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 507)
        other_owner = json.dumps({"owner_id": OWNER_B, "pool": "cpu", "source": "upload", "size_bytes": size}).encode()
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{object_b}", other_owner,
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 201)

    def test_concurrent_content_read_and_revoke_are_safe(self):
        data = self.small.read_bytes()
        status, _ = upload(self.service.port, OBJECT, OWNER_A, data)
        self.assertIn(status, (200, 201))
        status, _ = http(self.service.port, "POST", f"/v1/artifacts/{OBJECT}/complete", b"{}",
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        item = wait_final(self.service.port, OBJECT)
        self.assertEqual(item["status"], "verified")
        statuses = []
        errors = []
        def read():
            try:
                statuses.append(http(self.service.port, "GET",
                                     f"/v1/artifacts/{OBJECT}/content?digest={item['digest']}", token=READ)[0])
            except Exception as exc:
                errors.append(exc)
        threads = [threading.Thread(target=read) for _ in range(6)]
        for thread in threads:
            thread.start()
        time.sleep(0.01)
        status, _ = http(self.service.port, "POST", f"/v1/artifacts/{OBJECT}/revoke", b"{}",
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertTrue(all(status in (200, 404) for status in statuses), statuses)

    def test_invalid_upload_failed_no_content_and_retry_stays_failed(self):
        data = b"not a tar archive"
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{OBJECT}",
                         json.dumps({"owner_id": OWNER_A, "pool": "cpu", "source": "upload",
                                     "size_bytes": len(data)}).encode(),
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 201)
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{OBJECT}/chunks?offset=0", data,
                         headers={"X-Chunk-SHA256": hashlib.sha256(data).hexdigest()})
        self.assertEqual(status, 200)
        status, body = http(self.service.port, "POST", f"/v1/artifacts/{OBJECT}/complete", b"{}",
                            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertEqual(json_body(body)["status"], "checking")
        item = wait_final(self.service.port, OBJECT)
        self.assertEqual(item["status"], "failed")
        self.assertIn("tar", item["reason"])
        self.assertNotIn("/", item["reason"])
        status, body = http(self.service.port, "POST", f"/v1/artifacts/{OBJECT}/retry", b"{}",
                            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertEqual(json_body(body)["status"], "checking")
        self.assertEqual(wait_final(self.service.port, OBJECT)["status"], "failed")
        status, _ = http(self.service.port, "GET",
                         f"/v1/artifacts/{OBJECT}/content?digest=sha256:" + "0" * 64, token=READ)
        self.assertEqual(status, 404)

    def test_quota_and_expiry(self):
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{OBJECT}",
                         json.dumps({"owner_id": OWNER_A, "pool": "cpu", "source": "upload",
                                     "size_bytes": 10 * 1024 ** 3}).encode(),
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 507)
        self.service.stop()
        self.service = ServiceProcess(self.dir, "--upload-ttl", "0.2", tokens=self.tokens)
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{OBJECT2}",
                         json.dumps({"owner_id": OWNER_A, "pool": "cpu", "source": "upload",
                                     "size_bytes": 10}).encode(),
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 201)
        time.sleep(0.3)
        status, _ = http(self.service.port, "GET", f"/v1/artifacts/{OBJECT2}")
        self.assertEqual(status, 404)

    def test_concurrent_same_chunk_race_and_rate_limit(self):
        data = self.large.read_bytes()
        first = data[:8 * 1024 * 1024]
        status, _ = http(self.service.port, "PUT", f"/v1/artifacts/{OBJECT}",
                         json.dumps({"owner_id": OWNER_A, "pool": "cpu", "source": "upload",
                                     "size_bytes": len(data)}).encode(),
                         headers={"Content-Type": "application/json"})
        self.assertEqual(status, 201)
        results = []
        def send():
            results.append(http(self.service.port, "PUT", f"/v1/artifacts/{OBJECT}/chunks?offset=0", first,
                                headers={"X-Chunk-SHA256": hashlib.sha256(first).hexdigest()}))
        threads = [threading.Thread(target=send) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(result[0] for result in results), [200, 200])
        self.assertTrue(all(json_body(result[1])["offset"] == len(first) for result in results))
        # Create a verified object in the high-limit service, then restart with a burst limit.
        status, body = http(self.service.port, "POST", f"/v1/artifacts/{OBJECT}/revoke", b"{}",
                            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.service.stop()
        self.service = ServiceProcess(self.dir, "--rate-limit", "1", "--rate-burst", "2", tokens=self.tokens)
        statuses = [http(self.service.port, "GET", f"/v1/artifacts/{OBJECT}")[0] for _ in range(3)]
        self.assertEqual(statuses, [200, 200, 429])


    def test_enospc_does_not_advance_offset(self):
        store_dir = self.dir / "diskfull"
        settings = service_module.Settings(
            root=store_dir, write_token=WRITE, read_token=READ, limits=imagecheck.Limits(),
            max_object_bytes=1024, max_owner_bytes=1024, max_total_bytes=1024,
            upload_ttl=3600, failed_ttl=3600, rate_limit=0, rate_burst=1,
            registry_allowlist=[], registry_ca_file=None, allow_loopback_registry=False,
            registry_timeout=1)
        service = service_module.ArtifactService(settings)
        _, created = service.create_or_get(OBJECT, {"owner_id": OWNER_A, "pool": "cpu",
                                                     "source": "upload", "size_bytes": 4})
        self.assertEqual(created["offset"], 0)
        with mock.patch.object(service_module.os, "fsync", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(service_module.RequestError) as caught:
                service.put_chunk(OBJECT, 0, hashlib.sha256(b"data").hexdigest(), b"data")
        self.assertEqual(caught.exception.status, 507)
        self.assertEqual(service.get(OBJECT)[1]["offset"], 0)


class RegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("openssl"):
            raise unittest.SkipTest("openssl is required for the loopback HTTPS registry")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="r57-reg-")
        self.dir = pathlib.Path(self.tmp.name)
        self.ca, self.cert, self.key = certificates(self.dir)
        self.tokens = write_tokens(self.dir)
        self.manifest, self.blobs = registry_fixture()
        self.manifest_digest = "sha256:" + hashlib.sha256(self.manifest).hexdigest()
        self.registry = RegistryServer(self.cert, self.key, self.manifest, self.blobs)
        self.allow = [f"localhost:{self.registry.port}/test"]
        self.service = ServiceProcess(
            self.dir, "--registry-allowlist", ",".join(self.allow), "--registry-ca-file", str(self.ca),
            "--allow-loopback-registry", tokens=self.tokens)
        self.reference = f"localhost:{self.registry.port}/test/app:latest"

    def tearDown(self):
        self.service.stop()
        self.registry.stop()
        self.tmp.cleanup()

    def test_registry_upload_readback_and_reference_allowlist(self):
        status, created = upload(self.service.port, OBJECT, OWNER_A, b"", source="registry",
                                 reference=self.reference)
        self.assertEqual(status, 201)
        self.assertEqual(created["status"], "checking")
        item = wait_final(self.service.port, OBJECT)
        self.assertEqual(item["status"], "verified")
        self.assertTrue(item["digest"].startswith("sha256:"))
        status, content = http(self.service.port, "GET",
                               f"/v1/artifacts/{OBJECT}/content?digest={item['digest']}", token=READ)
        self.assertEqual(status, 200)
        self.assertTrue(content.startswith(b"oci-layout"))
        for _, headers in self.registry.requests:
            self.assertNotIn("authorization", {k.lower() for k in headers})
        # The same public repository can also be addressed by exact manifest digest.
        digest_ref = f"localhost:{self.registry.port}/test/app@{self.manifest_digest}"
        status, created = upload(self.service.port, OBJECT2, OWNER_A, b"", source="registry",
                                 reference=digest_ref)
        self.assertEqual(status, 201)
        self.assertEqual(wait_final(self.service.port, OBJECT2)["status"], "verified")
        # An unlisted repository cannot be fetched even if it returns a valid manifest.
        bad = f"localhost:{self.registry.port}/other/app:latest"
        status, _ = upload(self.service.port, "55555555-5555-4555-8555-555555555555", OWNER_A, b"",
                           source="registry", reference=bad)
        self.assertEqual(status, 201)
        failed = wait_final(self.service.port, "55555555-5555-4555-8555-555555555555")
        self.assertEqual(failed["status"], "failed")
        self.assertIn("allowlist", failed["reason"])

    def test_delayed_registry_check_recovers_after_restart_without_tag_drift(self):
        self.registry.delay_blobs = 1.0
        status, _ = upload(self.service.port, OBJECT, OWNER_A, b"", source="registry",
                           reference=self.reference)
        self.assertEqual(status, 201)
        deadline = time.time() + 10
        while time.time() < deadline:
            if any("/manifests/latest" in path for path, _ in self.registry.requests):
                break
            time.sleep(0.02)
        else:
            self.fail("registry manifest was not requested")
        time.sleep(0.2)
        self.service.stop()
        other_manifest, other_blobs = registry_fixture(padding=2048)
        self.registry.manifests["sha256:" + hashlib.sha256(other_manifest).hexdigest()] = other_manifest
        self.registry.tags["latest"] = other_manifest
        self.registry.blobs.update(other_blobs)
        self.registry.delay_blobs = 0
        self.service = ServiceProcess(
            self.dir, "--registry-allowlist", ",".join(self.allow), "--registry-ca-file", str(self.ca),
            "--allow-loopback-registry", tokens=self.tokens)
        item = wait_final(self.service.port, OBJECT)
        self.assertEqual(item["status"], "verified")
        self.assertEqual(item["digest"], self.manifest_digest,
                         "restart must continue the first pinned manifest rather than the changed tag")

    def test_revoke_cancels_late_registry_result_and_cleans_work(self):
        self.registry.delay_blobs = 0.8
        status, _ = upload(self.service.port, OBJECT, OWNER_A, b"", source="registry",
                           reference=self.reference)
        self.assertEqual(status, 201)
        deadline = time.time() + 10
        while time.time() < deadline:
            if any("/manifests/latest" in path for path, _ in self.registry.requests):
                break
            time.sleep(0.02)
        else:
            self.fail("registry manifest was not requested")
        status, body = http(self.service.port, "POST", f"/v1/artifacts/{OBJECT}/revoke", b"{}",
                            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertEqual(json_body(body)["status"], "revoked")
        time.sleep(1.1)
        status, body = http(self.service.port, "GET", f"/v1/artifacts/{OBJECT}")
        self.assertEqual(status, 200)
        self.assertEqual(json_body(body)["status"], "revoked")
        self.assertNotIn("digest", json_body(body))
        status, _ = http(self.service.port, "GET",
                         f"/v1/artifacts/{OBJECT}/content?digest={self.manifest_digest}", token=READ)
        self.assertEqual(status, 404)
        self.assertFalse((self.dir / "storage" / "work" / OBJECT).exists())

    def test_tag_is_pinned_on_first_resolution_and_retry_does_not_drift(self):
        # First attempt resolves the tag, then fails while fetching a layer blob.
        layer_digest = next(digest for digest in self.blobs
                            if digest != json.loads(self.manifest)["config"]["digest"])
        self.registry.fail_blobs_once.add(layer_digest)
        status, _ = upload(self.service.port, OBJECT, OWNER_A, b"", source="registry", reference=self.reference)
        self.assertEqual(status, 201)
        failed = wait_final(self.service.port, OBJECT)
        self.assertEqual(failed["status"], "failed")
        requests_after_failure = [path for path, _ in self.registry.requests]
        self.assertIn(f"/v2/test/app/manifests/latest", requests_after_failure)
        # Change the mutable tag to a different valid image; retry must use the pinned digest.
        other_manifest, other_blobs = registry_fixture(padding=4096)
        self.registry.manifests["sha256:" + hashlib.sha256(other_manifest).hexdigest()] = other_manifest
        self.registry.tags["latest"] = other_manifest
        self.registry.blobs.update(other_blobs)
        status, body = http(self.service.port, "POST", f"/v1/artifacts/{OBJECT}/retry", b"{}",
                            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertEqual(json_body(body)["status"], "checking")
        item = wait_final(self.service.port, OBJECT)
        self.assertEqual(item["status"], "verified")
        self.assertEqual(item["digest"], self.manifest_digest)
        paths = [path for path, _ in self.registry.requests]
        self.assertIn(f"/v2/test/app/manifests/{self.manifest_digest}", paths)

    def test_registry_rejects_auth_and_redirect_without_following(self):
        # Local resolver rejects an auth challenge without discovering a token realm.
        # Build a minimal HTTPS server that answers 401; keep the test fully loopback.
        class Unauthorized(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Bearer realm="https://127.0.0.1/auth"')
                self.end_headers()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Unauthorized)
        port = httpd.server_address[1]
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(self.cert), str(self.key))
        httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            reference = f"localhost:{port}/test/app:latest"
            allow = [f"localhost:{port}/test"]
            resolver = registry.RegistryResolver(allow, ca_file=str(self.ca), allow_loopback=True)
            with self.assertRaisesRegex(registry.RegistryError, "authentication"):
                resolver.resolve(reference, None, self.dir / "work", imagecheck.Limits())
            self.assertEqual(resolver.allowlist, allow)
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)

        class Redirect(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", "https://example.invalid/outside")
                self.end_headers()
        httpd2 = ThreadingHTTPServer(("127.0.0.1", 0), Redirect)
        port2 = httpd2.server_address[1]
        context2 = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context2.load_cert_chain(str(self.cert), str(self.key))
        httpd2.socket = context2.wrap_socket(httpd2.socket, server_side=True)
        thread2 = threading.Thread(target=httpd2.serve_forever, daemon=True)
        thread2.start()
        try:
            reference2 = f"localhost:{port2}/test/app:latest"
            resolver2 = registry.RegistryResolver([f"localhost:{port2}/test"], ca_file=str(self.ca),
                                                  allow_loopback=True)
            with self.assertRaisesRegex(registry.RegistryError, "redirect"):
                resolver2.resolve(reference2, None, self.dir / "work2", imagecheck.Limits())
        finally:
            httpd2.shutdown()
            httpd2.server_close()
            thread2.join(timeout=5)


if __name__ == "__main__":
    unittest.main()

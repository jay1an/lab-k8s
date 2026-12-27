import http.client
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch

from fakes import FakeKube, FakeQuota, LocalTree, USER, executor_directory, platform_config

from lab_storage import api, config as config_module, model, provisioner


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path, timeout=10):
        super().__init__("localhost", timeout=timeout)
        self.socket_path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


class ExecutorDirectoryTests(unittest.TestCase):
    def test_socket_is_private_and_short_even_in_a_deep_checkout(self):
        with tempfile.TemporaryDirectory() as parent:
            long_path = Path(parent) / ("student-" * 15) / "实验项目 A"
            long_path.mkdir(parents=True)
            with patch.object(tempfile, "tempdir", str(long_path)), executor_directory() as root:
                self.assertEqual(os.stat(root).st_mode & 0o777, 0o700)
                config = config_module.validate(platform_config(root))
                self.assertEqual(Path(config["socket"]).parent.parent, Path(root))
                self.assertLessEqual(len(os.fsencode(config["socket"])), 100)
                with self.assertRaisesRegex(ValueError, "socket must be a short"):
                    config_module.validate(platform_config(root, socket="/" + "x" * 100))
            self.assertFalse(Path(root).exists())
            self.assertEqual(list(long_path.iterdir()), [])


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = executor_directory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = config_module.validate(platform_config(self.root))
        self.kube = FakeKube()
        self.kube.namespaces["coder-u-" + USER] = USER
        self.service = provisioner.Provisioner(self.config, FakeQuota(), LocalTree(), self.kube, sleep=lambda _: None)
        self.token = "t" * 48
        self.token_path = self.root / "token"
        self.token_path.write_text(self.token + "\n")
        self.token_path.chmod(0o600)
        self.socket_path = str(self.root / "executor.sock")
        self.context = {"provisioner": self.service, "token": api.read_token(self.token_path),
                        "allowed_uids": {os.getuid()}}
        self.server = api.Server(self.socket_path, self.context)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def call(self, method, path, body=None, token=True, headers=None):
        connection = UnixConnection(self.socket_path)
        try:
            request_headers = dict(headers or {})
            if token:
                request_headers["Authorization"] = "Bearer " + self.token
            payload = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
            connection.request(method, path, body=payload, headers=request_headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read() or b"{}")
        finally:
            connection.close()

    def test_socket_is_private(self):
        self.assertEqual(os.stat(self.socket_path).st_mode & 0o777, 0o600)

    def test_requests_without_the_service_token_are_refused(self):
        status, body = self.call("GET", "/healthz", token=False)
        self.assertEqual(status, 403)
        self.assertEqual(body["error"]["code"], "ACCESS_DENIED")
        self.context["allowed_uids"] = {os.getuid() + 1}
        status, _ = self.call("GET", "/healthz")
        self.assertEqual(status, 403)

    def test_only_bounded_json_with_known_fields_is_accepted(self):
        status, body = self.call("POST", "/v1/homes", b"not json")
        self.assertEqual((status, body["error"]["code"]), (400, "INVALID_REQUEST"))
        status, _ = self.call("POST", "/v1/homes", {"task_id": "task-0001", "coder_user_id": USER,
                                                    "username": "jay1an", "quota_mib": 32, "uid": 0})
        self.assertEqual(status, 400)
        status, body = self.call("POST", "/v1/homes", {"task_id": "task-0001", "coder_user_id": USER,
                                                      "username": "jay1an", "quota_mib": 0})
        self.assertEqual(status, 400)

    def test_provision_and_status_round_trip(self):
        body = {"task_id": "task-0001", "coder_user_id": USER, "username": "jay1an", "quota_mib": 32}
        status, result = self.call("POST", "/v1/homes", body)
        self.assertEqual(status, 200)
        self.assertEqual(result["state"], "READY")
        self.assertEqual(result["home"]["claim"], "home-" + model.id32(USER))
        status, again = self.call("GET", "/v1/homes/" + USER)
        self.assertEqual(status, 200)
        self.assertEqual(again, result)
        status, missing = self.call("GET", "/v1/homes/22222222-2222-4222-8222-222222222222")
        self.assertEqual((status, missing["error"]["code"]), (404, "HOME_NOT_READY"))

    def test_unsupported_methods_and_paths_are_rejected(self):
        status, body = self.call("PUT", "/v1/homes", b"{}")
        self.assertEqual((status, body["error"]["code"]), (405, "METHOD_NOT_ALLOWED"))
        status, body = self.call("GET", "/v1/admin/all")
        self.assertEqual((status, body["error"]["code"]), (404, "NOT_FOUND"))


class TokenTests(unittest.TestCase):
    def test_token_file_must_be_private_and_long_enough(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "token"
            path.write_text("short\n")
            path.chmod(0o600)
            with self.assertRaises(ValueError):
                api.read_token(path)
            path.write_text("x" * 64)
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                api.read_token(path)


if __name__ == "__main__":
    unittest.main()

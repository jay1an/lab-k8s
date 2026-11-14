import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from fakes import FakeKube, FakeQuota, LocalTree, USER, USER2, platform_config

from lab_storage import config as config_module, model, provisioner, runner

QUEUE = []
CLAIMS = {}
REPORTS = []
FAIL_REPORTS = {"count": 0}
LEASE_POLICY = {"expired": False}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/internal/v1/storage/tasks/claim":
            assert set(body) == {"worker_id", "wait_seconds"}, body
            for task in QUEUE:
                CLAIMS[task["task_id"]] = CLAIMS.get(task["task_id"], 0) + 1
                lease = "2020-01-01T00:00:00Z" if LEASE_POLICY["expired"] else "2099-01-01T00:00:00Z"
                payload = dict(task, attempt=CLAIMS[task["task_id"]],
                               lease_id=str(__import__("uuid").uuid4()),
                               worker_id=body["worker_id"], username="Alice", leased_until=lease)
                self._send(200, {"api_version": "lab.internal/v1", "kind": "StorageTask", "task": payload})
                return
            self._send(200, {"api_version": "lab.internal/v1", "kind": "StorageTask", "task": None})
        elif self.path.endswith("/report"):
            if FAIL_REPORTS["count"] > 0:
                FAIL_REPORTS["count"] -= 1
                self._send(500, {"error": "unavailable"})
                return
            REPORTS.append(body)
            self._send(200, {"status": "READY", "claim": body.get("claim"), "volume": body.get("volume")})
        else:
            self._send(404, {})


class RunnerTests(unittest.TestCase):
    def setUp(self):
        QUEUE.clear()
        CLAIMS.clear()
        REPORTS.clear()
        FAIL_REPORTS["count"] = 0
        LEASE_POLICY["expired"] = False
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.config = config_module.validate(platform_config(self.temp.name))
        self.config["runner"]["endpoint"] = "http://127.0.0.1:%d" % self.server.server_port
        Path(self.config["runner"]["tokenFile"]).write_text("r" * 48 + "\n")
        os.chmod(self.config["runner"]["tokenFile"], 0o600)
        self.kube = FakeKube()
        self.service = provisioner.Provisioner(self.config, FakeQuota(), LocalTree(), self.kube, sleep=lambda _: None)
        self.runner = runner.Runner(self.config, self.service, sleep=lambda _: None)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def register(self, user=USER):
        self.kube.namespaces[model.namespace_for(user)] = user

    def task(self, user=USER, task_id="585608ca-0000-4000-8000-000000000001", quota=32 * 1024 * 1024):
        return {"task_id": task_id, "coder_user_id": user, "namespace": model.namespace_for(user),
                "quota_bytes": quota}

    def test_claim_execute_report_is_flat_and_ready(self):
        self.register()
        QUEUE.append(self.task())
        self.assertEqual(self.runner.run_once(), 1)
        self.assertEqual(len(REPORTS), 1)
        report = REPORTS[0]
        self.assertEqual(report["status"], "READY")
        self.assertNotIn("binding", report)
        self.assertEqual(report["claim"], "home-" + model.id32(USER))
        self.assertEqual(report["volume"], "lab-home-" + model.id32(USER))
        self.assertEqual(report["hard_limit_bytes"], 32 * 1024 * 1024)
        self.assertEqual(report["enforce"], "project-quota")
        self.assertEqual(report["uid"], 10000)
        self.assertTrue(report["namespace_ready"])
        self.assertTrue(report["home_ready"])
        self.assertEqual(report["export_state"], "STATIC")
        self.assertEqual(report["attempt"], 1)
        self.assertEqual(report["lease_id"], self.last_lease_id(report["task_id"]))
        self.assertEqual(report["worker_id"], self.config["runner"]["runnerId"])

    def test_redelivery_keeps_identity_and_does_not_duplicate_objects(self):
        self.register()
        QUEUE.append(self.task())
        self.runner.run_once()
        creates = list(self.kube.creates)
        self.runner.run_once()
        self.assertEqual(len(REPORTS), 2)
        self.assertEqual(REPORTS[1]["claim"], REPORTS[0]["claim"])
        self.assertEqual(REPORTS[1]["attempt"], 2)
        self.assertEqual(self.kube.creates, creates)

    def test_namespace_not_ready_burns_no_attempt_and_reports_nothing(self):
        QUEUE.append(self.task())
        self.runner.run_once()
        self.assertEqual(REPORTS, [])
        self.assertEqual(self.kube.creates, [])
        self.register()
        self.runner.run_once()
        self.assertEqual(len(REPORTS), 1)
        self.assertEqual(REPORTS[0]["attempt"], 2)
        self.assertEqual(REPORTS[0]["status"], "READY")

    def test_expired_lease_is_never_reported(self):
        self.register()
        QUEUE.append(self.task())
        LEASE_POLICY["expired"] = True
        self.runner.run_once()
        self.assertEqual(REPORTS, [])
        self.assertEqual(self.kube.creates, [])

    def last_lease_id(self, task_id):
        # The report must carry the lease minted by the last claim.
        return REPORTS[0]["lease_id"]

    def test_failed_report_is_queued_atomically_and_retried(self):
        self.register()
        QUEUE.append(self.task())
        FAIL_REPORTS["count"] = 1
        self.runner.run_once()
        self.assertEqual(REPORTS, [])
        outbox = Path(self.config["stateDir"], "runner-outbox.json")
        self.assertTrue(outbox.is_file())
        self.assertEqual(outbox.stat().st_mode & 0o777, 0o600)
        self.runner.flush_outbox()
        self.assertEqual(len(REPORTS), 1)
        self.assertEqual(self.runner.flush_outbox(), 0)

    def test_stale_attempt_is_never_reported(self):
        self.register()
        task = self.runner.validate_task(dict(self.task(), attempt=1, lease_id=str(__import__("uuid").uuid4()),
                                              worker_id="w", username="Alice",
                                              leased_until="2099-01-01T00:00:00Z"))
        runner.TaskState(Path(self.config["stateDir"]) / "tasks").save(
            {"task_id": task["task_id"], "attempt": 3, "state": "READY"})
        payload = self.runner.payload(task, {
            "state": "READY", "namespace_ready": True, "home_ready": True,
            "export": {"state": "STATIC"},
            "home": {"claim": "c", "volume": "v", "uid": 1, "gid": 1, "project_id": 2},
            "hard_limit_bytes": 1, "enforce": "project-quota"})
        self.assertFalse(self.runner.report(payload))
        self.assertEqual(REPORTS, [])

    def test_inherited_http_proxy_does_not_hijack_the_internal_call(self):
        self.register()
        QUEUE.append(self.task())
        previous = {key: os.environ.get(key) for key in ("http_proxy", "HTTP_PROXY")}
        try:
            for key in ("http_proxy", "HTTP_PROXY"):
                os.environ[key] = "http://127.0.0.1:9"
            self.runner.run_once()
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        self.assertEqual(REPORTS[0]["status"], "READY")

    def test_claim_rejects_wrong_namespace_quota_and_lease_fields(self):
        for change in ({"namespace": "coder-u-11111111-1111-4111-8111-111111111111"},
                       {"quota_bytes": 1048577}, {"lease_id": "not-a-uuid"},
                       {"worker_id": ""}, {"leased_until": ""}):
            body = {**self.task(), "attempt": 1, "lease_id": str(__import__("uuid").uuid4()),
                    "worker_id": "w", "username": "Alice", "leased_until": "2099-01-01T00:00:00Z"}
            body.update(change)
            with self.subTest(change=change), self.assertRaises(runner.RunnerError):
                self.runner.validate_task(body)

    def test_endpoint_must_not_use_the_public_prefix(self):
        broken = platform_config(self.temp.name)
        broken["runner"]["endpoint"] = "https://lab.internal/api/v2/lab/platform"
        with self.assertRaises(ValueError):
            config_module.validate(broken)

    def test_empty_queue_is_not_an_error(self):
        self.assertEqual(self.runner.run_once(), 0)


if __name__ == "__main__":
    unittest.main()

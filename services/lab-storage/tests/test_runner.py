import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from fakes import FakeKube, FakeQuota, LocalTree, USER, USER2, platform_config

from lab_storage import config as config_module, model, provisioner, runner

TASKS = []
RESULTS = []
FAIL_RESULTS = {"count": 0}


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
        if self.path.endswith("/lease"):
            self._send(200, {"tasks": TASKS})
        elif self.path.endswith("/result"):
            if FAIL_RESULTS["count"] > 0:
                FAIL_RESULTS["count"] -= 1
                self._send(500, {"error": "unavailable"})
            else:
                RESULTS.append((self.path, body))
                self._send(200, {"accepted": True})
        else:
            self._send(404, {})


class RunnerTests(unittest.TestCase):
    def setUp(self):
        TASKS.clear()
        RESULTS.clear()
        FAIL_RESULTS["count"] = 0
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.config = config_module.validate(platform_config(self.temp.name))
        self.config["runner"]["endpoint"] = "http://127.0.0.1:%d" % self.server.server_port
        token = self.config["runner"]["tokenFile"]
        Path(token).write_text("r" * 48 + "\n")
        os.chmod(token, 0o600)
        self.kube = FakeKube()
        self.kube.namespaces["coder-u-" + USER] = USER
        self.service = provisioner.Provisioner(self.config, FakeQuota(), LocalTree(), self.kube, sleep=lambda _: None)
        self.runner = runner.Runner(self.config, self.service)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def task(self, user=USER, task_id="task-0001", quota=32 * 1024 * 1024, name="Alice"):
        return {"task_id": task_id, "coder_user_id": user, "display_username": name,
                "quota_bytes": quota, "action": "provision"}

    def test_task_round_trip_and_idempotent_redelivery(self):
        TASKS.append(self.task())
        self.assertEqual(self.runner.run_once(), 1)
        self.assertEqual(len(RESULTS), 1)
        _, result = RESULTS[0]
        self.assertEqual(result["state"], "READY")
        self.assertTrue(result["namespace_ready"])
        self.assertTrue(result["home_ready"])
        self.assertEqual(result["binding"]["namespace"], "coder-u-" + USER)
        self.assertEqual(result["binding"]["claim"], "home-" + model.id32(USER))
        creates = list(self.kube.creates)
        self.runner.run_once()
        self.assertEqual(len(RESULTS), 2)
        self.assertEqual(self.kube.creates, creates)
        self.assertEqual(RESULTS[1][1]["binding"], RESULTS[0][1]["binding"])

    def test_display_name_case_is_accepted(self):
        TASKS.append(self.task(name="Alice.Smith"))
        self.runner.run_once()
        self.assertEqual(RESULTS[0][1]["state"], "READY")

    def test_failed_task_is_reported_without_home_ready(self):
        TASKS.append(self.task(user=USER2))
        self.runner.run_once()
        _, result = RESULTS[0]
        self.assertEqual(result["state"], "FAILED")
        self.assertFalse(result["namespace_ready"])
        self.assertFalse(result["home_ready"])
        self.assertEqual(result["error"]["code"], "STORAGE_UNAVAILABLE")

    def test_result_is_queued_and_retried_when_the_api_is_down(self):
        TASKS.append(self.task())
        FAIL_RESULTS["count"] = 1
        self.runner.run_once()
        self.assertEqual(RESULTS, [])
        self.assertTrue(Path(self.config["stateDir"], "runner-outbox.jsonl").exists())
        self.runner.flush_outbox()
        self.assertEqual(len(RESULTS), 1)
        self.assertEqual(self.runner.flush_outbox(), 0)

    def test_task_without_a_namespace_is_reported_failed(self):
        TASKS.append({"task_id": "task-0002", "coder_user_id": USER, "display_username": "a",
                      "quota_bytes": 1048576, "action": "provision"})
        self.runner.run_once()
        _, result = RESULTS[0]
        self.assertEqual(result["state"], "FAILED")
        self.assertFalse(result["namespace_ready"])
        self.assertEqual(result["error"]["code"], "STORAGE_UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()

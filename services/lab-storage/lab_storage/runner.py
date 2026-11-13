"""Task runner: pull provisioning work from the Lab API, execute locally, report.

The Lab API (W2) never receives the executor's Unix socket or root credentials.
It only hands out signed/authenticated tasks over HTTPS; this runner runs on the
storage node, invokes the same executor used for local administration, and posts
a trusted result back. Reporting is retried from a durable outbox so a network
blip cannot lose a completed binding.

Contract (candidate, for W2 alignment):

    POST {endpoint}/internal/v1/storage/tasks/lease
    {"runner_id": "...", "lease_seconds": 60, "limit": 1}
      -> {"tasks": [{"task_id": "...", "coder_user_id": "<uuid>",
                     "display_username": "Alice", "quota_bytes": 107374182400,
                     "action": "provision"}]}

    POST {endpoint}/internal/v1/storage/tasks/{task_id}/result
    {"task_id": "...", "coder_user_id": "...", "state": "READY",
     "namespace_ready": true, "home_ready": true,
     "binding": {"uid":10000,"gid":10000,"project_id":100000,
                 "namespace":"coder-u-...","claim":"home-...",
                 "volume":"lab-home-...","quota_mib":102400},
     "export": {"state": "READY"}, "error": null}

Both calls use ``Authorization: Bearer <runner token>``. The token file is
root-owned 0600 and is not the inbound executor token.
"""
import json
import os
from pathlib import Path
import ssl
import stat
import time
import urllib.error
import urllib.request

from . import model
from .kube import Conflict
from .provisioner import ProvisioningError


class RunnerError(RuntimeError):
    pass


def _token(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    st = os.fstat(fd)
    try:
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_mode & 0o077 or st.st_size > 4096:
            raise RunnerError("runner token file must be a private regular file")
        value = os.read(fd, 4097).strip()
    finally:
        os.close(fd)
    if len(value) < 32:
        raise RunnerError("runner token must contain at least 32 bytes")
    return value.decode()


class Runner:
    def __init__(self, config, service, opener=None, sleep=time.sleep):
        self.config = config
        self.service = service
        self.sleep = sleep
        self.token = _token(config["runner"]["tokenFile"])
        self.context = None
        if config["runner"]["caFile"]:
            self.context = ssl.create_default_context(cafile=config["runner"]["caFile"])
        self.opener = opener or (lambda request, timeout: urllib.request.urlopen(
            request, timeout=timeout, context=self.context))
        self.outbox = Path(config["stateDir"]) / "runner-outbox.jsonl"

    # ---- transport -------------------------------------------------------
    def _call(self, method, path, payload=None):
        url = self.config["runner"]["endpoint"] + path
        data = None if payload is None else json.dumps(payload).encode()
        request = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": "Bearer " + self.token,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Lab-Service": "lab-storage",
        })
        try:
            with self.opener(request, 30) as response:
                body = response.read(1 << 20)
                if response.status >= 300:
                    raise RunnerError("Lab API returned %s" % response.status)
        except urllib.error.HTTPError as error:
            raise RunnerError("Lab API returned %s" % error.code) from None
        except (urllib.error.URLError, OSError, ssl.SSLError) as error:
            raise RunnerError("Lab API is unreachable: %s" % type(error).__name__) from None
        try:
            return json.loads(body or b"{}")
        except ValueError:
            raise RunnerError("Lab API returned non-JSON") from None

    def lease(self):
        document = self._call("POST", "/internal/v1/storage/tasks/lease", {
            "runner_id": self.config["runner"]["runnerId"],
            "lease_seconds": self.config["runner"]["leaseSeconds"],
            "limit": 1,
        })
        tasks = document.get("tasks", [])
        if not isinstance(tasks, list) or len(tasks) > 8:
            raise RunnerError("lease response has an unexpected shape")
        return tasks

    def report(self, result):
        try:
            self._call("POST", "/internal/v1/storage/tasks/%s/result" % result["task_id"], result)
            return True
        except RunnerError:
            self._queue(result)
            return False

    def _queue(self, result):
        self.outbox.parent.mkdir(parents=True, exist_ok=True)
        with open(self.outbox, "a") as stream:
            stream.write(json.dumps(result, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def flush_outbox(self):
        try:
            lines = self.outbox.read_text().splitlines()
        except FileNotFoundError:
            return 0
        remaining = []
        for line in lines:
            result = json.loads(line)
            try:
                self._call("POST", "/internal/v1/storage/tasks/%s/result" % result["task_id"], result)
            except RunnerError:
                remaining.append(line)
        self.outbox.write_text(("\n".join(remaining) + "\n") if remaining else "")
        return len(remaining)

    # ---- task handling ---------------------------------------------------
    def handle(self, task):
        """Trusted task -> executor call -> result document. Never raises for a task failure."""
        task_id = model.task_id(task.get("task_id"))
        coder_user_id = model.canonical_uuid(task.get("coder_user_id"))
        if task.get("action", "provision") != "provision":
            raise RunnerError("unsupported task action")
        body = {
            "task_id": task_id,
            "coder_user_id": coder_user_id,
            "username": model.username(task.get("display_username")),
            "quota_mib": model.quota_mib_from_bytes(task.get("quota_bytes")),
        }
        try:
            result = self.service.provision(body)
        except (Conflict, ProvisioningError, model.RequestError) as error:
            return {
                "task_id": task_id, "coder_user_id": coder_user_id, "state": "FAILED",
                "namespace_ready": False, "home_ready": False, "binding": None,
                "export": None,
                "error": {"code": "STORAGE_UNAVAILABLE", "message": str(error)[:300]},
            }
        return {
            "task_id": task_id, "coder_user_id": coder_user_id, "state": result["state"],
            "namespace_ready": result["namespace_ready"], "home_ready": result["home_ready"],
            "binding": {
                "uid": result["home"]["uid"], "gid": result["home"]["gid"],
                "project_id": result["home"]["project_id"], "quota_mib": result["home"]["quota_mib"],
                "namespace": result["home"]["namespace"], "claim": result["home"]["claim"],
                "volume": result["home"]["volume"],
            },
            "export": result.get("export") or {},
            "error": None if result["state"] == "READY" else {
                "code": "STORAGE_UNAVAILABLE", "message": result.get("error") or "provisioning failed"},
        }

    def run_once(self):
        self.flush_outbox()
        tasks = self.lease()
        for task in tasks:
            self.report(self.handle(task))
        return len(tasks)

    def serve(self, once=False):
        backoff = self.config["runner"]["pollSeconds"]
        while True:
            try:
                processed = self.run_once()
                backoff = self.config["runner"]["pollSeconds"]
                if once:
                    return 0
                if not processed:
                    self.sleep(backoff)
            except RunnerError:
                if once:
                    return 1
                self.sleep(backoff)
                backoff = min(backoff * 2, 60)


def serve(config, service, once=False):
    runner = Runner(config, service)
    return runner.serve(once=once)

"""Storage task runner for the frozen W2 v1.1 internal contract.

Flow (contracts/FREEZE-v1.1.md, W2 ref `coordination-round3-v1`):

    POST {internal}/internal/v1/storage/tasks/claim
      {"worker_id": "...", "wait_seconds": 0}
      -> {"api_version":"lab.internal/v1","kind":"StorageTask","task": null|{...}}

    POST {internal}/internal/v1/storage/tasks/{task_id}/report
      flat StorageTaskReport: status/claim/volume/uid/gid/project_id/
      hard_limit_bytes/enforce plus namespace/home/export evidence.

The endpoint is the **internal listener** and must not contain the public
`/api/v2/lab/platform` prefix. The public listener rejects service roles.

Lease fencing is persisted locally per task (attempt + leased_until): a claim
with an older attempt is ignored, and a result from an older attempt is never
reported over a newer one. A successful provisioning whose report fails is kept
in an atomic on-disk outbox, so a retry re-reports the same binding instead of
allocating a second identity or volume.

Internal calls bypass inherited `http_proxy`/`https_proxy`: the platform
endpoint is reached directly, and the process environment is never modified.
"""
import datetime
import json
import os
from pathlib import Path
import secrets
import ssl
import stat
import time
import urllib.error
import urllib.request

from . import model
from .kube import Conflict, KubeError
from .provisioner import ProvisioningError


class RunnerError(RuntimeError):
    pass


def _private(path, mode=0o600):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    st = os.fstat(fd)
    try:
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or stat.S_IMODE(st.st_mode) != mode:
            raise RunnerError("expected a private regular file: " + str(path))
        return os.read(fd, 1 << 20)
    finally:
        os.close(fd)


def _atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.parent / ("." + path.name + "-" + secrets.token_hex(8))
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


class TaskState:
    """Per-task lease/attempt record; the fencing source of truth on this host."""

    def __init__(self, directory):
        self.directory = Path(directory)

    def _path(self, task_id):
        return self.directory / (task_id + ".json")

    def load(self, task_id):
        try:
            raw = _private(self._path(task_id))
        except FileNotFoundError:
            return None
        document = json.loads(raw)
        if not isinstance(document, dict) or document.get("task_id") != task_id:
            raise RunnerError("task state is corrupt")
        return document

    def save(self, document):
        _atomic_json(self._path(document["task_id"]), document)


class Outbox:
    """Atomic, bounded queue of results whose report has not been accepted yet."""

    def __init__(self, path):
        self.path = Path(path)

    def load(self):
        try:
            document = json.loads(_private(self.path))
        except FileNotFoundError:
            return {}
        if not isinstance(document, dict) or document.get("version") != 1 or not isinstance(document.get("results"), dict):
            raise RunnerError("outbox is corrupt")
        return document["results"]

    def save(self, results):
        _atomic_json(self.path, {"version": 1, "results": results})

    def put(self, payload):
        results = self.load()
        current = results.get(payload["task_id"])
        if current is not None and current.get("attempt", 0) > payload.get("attempt", 0):
            return
        results[payload["task_id"]] = payload
        self.save(results)

    def drop(self, task_id, attempt):
        results = self.load()
        current = results.get(task_id)
        if current is not None and current.get("attempt", 0) <= attempt:
            results.pop(task_id, None)
            self.save(results)


class Runner:
    def __init__(self, config, service, opener=None, sleep=time.sleep):
        self.config = config
        self.service = service
        self.sleep = sleep
        self.token = _private(config["runner"]["tokenFile"]).strip().decode()
        if len(self.token) < 24:
            raise RunnerError("runner token must contain at least 24 bytes")
        self.worker_id = config["runner"]["runnerId"]
        self.state = TaskState(Path(config["stateDir"]) / "tasks")
        self.outbox = Outbox(Path(config["stateDir"]) / "runner-outbox.json")
        self.last_response = None
        self.context = None
        if config["runner"]["caFile"]:
            self.context = ssl.create_default_context(cafile=config["runner"]["caFile"])
        # Empty ProxyHandler: never use http_proxy/https_proxy for the internal
        # listener, and never rewrite the process environment.
        handlers = [urllib.request.ProxyHandler({})]
        if self.context is not None:
            handlers.append(urllib.request.HTTPSHandler(context=self.context))
        self.opener = opener or urllib.request.build_opener(*handlers).open

    # ---- transport -------------------------------------------------------
    def _call(self, method, path, payload=None):
        url = self.config["runner"]["endpoint"] + path
        data = None if payload is None else json.dumps(payload).encode()
        request = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": "Bearer " + self.token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        })
        try:
            with self.opener(request, timeout=30) as response:
                body = response.read(1 << 20)
                status = response.status
        except urllib.error.HTTPError as error:
            raise RunnerError("Lab API returned %s" % error.code) from None
        except (urllib.error.URLError, OSError, ssl.SSLError) as error:
            raise RunnerError("Lab API is unreachable: %s" % type(error).__name__) from None
        if status >= 300:
            raise RunnerError("Lab API returned %s" % status)
        try:
            return json.loads(body or b"{}")
        except ValueError:
            raise RunnerError("Lab API returned non-JSON") from None

    # ---- contract validation --------------------------------------------
    def validate_task(self, task):
        if not isinstance(task, dict):
            raise RunnerError("claim response task is not an object")
        required = {"task_id", "coder_user_id", "namespace", "quota_bytes", "attempt",
                    "lease_id", "worker_id", "username", "leased_until"}
        missing = required - set(task)
        if missing:
            raise RunnerError("task is missing " + ",".join(sorted(missing)))
        task_id = str(task["task_id"])
        user_id = model.canonical_uuid(task["coder_user_id"])
        namespace = task["namespace"]
        if namespace != model.namespace_for(user_id):
            raise RunnerError("task namespace does not match the server derivation")
        try:
            quota_mib = model.quota_mib_from_bytes(task["quota_bytes"])
        except model.RequestError as error:
            raise RunnerError(str(error)) from None
        attempt = task["attempt"]
        if type(attempt) is not int or attempt < 1:
            raise RunnerError("task attempt is invalid")
        try:
            lease_id = model.canonical_uuid(task["lease_id"])
        except model.RequestError:
            raise RunnerError("task lease_id is not a canonical UUID") from None
        worker_id = task["worker_id"]
        if not isinstance(worker_id, str) or not 1 <= len(worker_id) <= 128:
            raise RunnerError("task worker_id is invalid")
        leased_until = task["leased_until"]
        if not isinstance(leased_until, str) or not leased_until:
            raise RunnerError("task leased_until is missing")
        operation = task.get("operation", "provision")
        if operation not in ("provision", "resize"):
            raise RunnerError("task operation is invalid")
        previous_quota_bytes = task.get("previous_quota_bytes")
        if operation == "resize":
            if previous_quota_bytes is None:
                raise RunnerError("resize task is missing previous_quota_bytes")
            try:
                previous_mib = model.quota_mib_from_bytes(previous_quota_bytes)
            except model.RequestError as error:
                raise RunnerError(str(error)) from None
        else:
            if previous_quota_bytes is not None:
                raise RunnerError("provision task must not carry previous_quota_bytes")
            previous_mib = None
        return {
            "task_id": task_id,
            "coder_user_id": user_id,
            "namespace": namespace,
            "quota_bytes": task["quota_bytes"],
            "quota_mib": quota_mib,
            "username": model.username(task["username"]),
            "attempt": attempt,
            "lease_id": lease_id,
            "worker_id": worker_id,
            "leased_until": leased_until,
            "operation": operation,
            "previous_quota_mib": previous_mib,
            "previous_quota_bytes": previous_quota_bytes,
        }

    def claim(self):
        response = self._call("POST", "/internal/v1/storage/tasks/claim", {
            "worker_id": self.worker_id,
            "wait_seconds": min(self.config["runner"]["pollSeconds"], 30),
        })
        if not isinstance(response, dict) or "task" not in response:
            raise RunnerError("claim response has an unexpected shape")
        if response.get("kind") not in (None, "StorageTask"):
            raise RunnerError("claim response kind is not StorageTask")
        return response["task"]

    # ---- reporting -------------------------------------------------------
    def payload(self, task, result):
        ready = result["state"] == "READY"
        export_state = (result.get("export") or {}).get("state")
        exported = export_state in ("READY", "STATIC")
        document = {
            "status": "READY" if ready else "FAILED",
            "task_id": task["task_id"],
            "coder_user_id": task["coder_user_id"],
            "namespace": task["namespace"],
            "attempt": task["attempt"],
            "lease_id": task["lease_id"],
            "worker_id": task["worker_id"],
            "leased_until": task["leased_until"],
            "namespace_ready": bool(result.get("namespace_ready")),
            "home_ready": bool(result.get("home_ready")) and exported,
            "export_state": export_state if export_state in ("READY", "STATIC") else "UNKNOWN",
            "export_verified": exported,
            "retryable": not ready,
        }
        if ready:
            home = result["home"]
            document.update({
                "claim": home["claim"],
                "volume": home["volume"],
                "uid": home["uid"],
                "gid": home["gid"],
                "project_id": home["project_id"],
                "hard_limit_bytes": result["hard_limit_bytes"],
                "enforce": result["enforce"],
                **({"used_bytes": result["used_bytes"]} if isinstance(result.get("used_bytes"), int) else {}),
            })
        elif result.get("error"):
            document.update({"error_code": result["error"].get("code", "STORAGE_UNAVAILABLE"),
                             "error_message": result["error"].get("message", "")[:300]})
        return document

    def report(self, payload):
        level = self.state.load(payload["task_id"])
        if level is not None and payload.get("attempt", 0) < level.get("attempt", 0):
            return False  # a newer lease took over; never overwrite it
        try:
            self.last_response = self._call(
                "POST", "/internal/v1/storage/tasks/%s/report" % payload["task_id"], payload)
            level = level or {"task_id": payload["task_id"]}
            level.update({"attempt": payload["attempt"], "state": payload["status"],
                          "leased_until": payload.get("leased_until")})
            self.state.save(level)
            self.outbox.drop(payload["task_id"], payload["attempt"])
            return True
        except RunnerError:
            self.outbox.put(payload)
            return False

    def flush_outbox(self):
        results = self.outbox.load()
        for payload in list(results.values()):
            try:
                self.report(payload)
            except RunnerError:
                continue
        return len(self.outbox.load())

    # ---- execution -------------------------------------------------------
    def _lease_live(self, task):
        try:
            expires = datetime.datetime.fromisoformat(task["leased_until"].replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            return False
        now = datetime.datetime.now(datetime.timezone.utc)
        return now < expires

    def _fail(self, task, code, message):
        return {"task_id": task["task_id"], "coder_user_id": task["coder_user_id"],
                "state": "FAILED", "namespace_ready": False, "home_ready": False,
                "export": None, "error": {"code": code, "message": message[:300]}}

    def handle(self, raw):
        task = self.validate_task(raw)
        level = self.state.load(task["task_id"])
        if level is not None and task["attempt"] < level.get("attempt", 0):
            return False  # stale claim, ignore silently
        try:
            owner = self.service.kube.namespace_owner(task["namespace"])
        except KubeError:
            owner = None
        if owner != task["coder_user_id"]:
            # Do not burn a business attempt on a not-yet-ready namespace: leave
            # the lease to expire and report nothing.
            return False
        if not self._lease_live(task):
            return False
        try:
            body = {"task_id": task["task_id"], "coder_user_id": task["coder_user_id"],
                    "username": task["username"], "quota_mib": task["quota_mib"]}
            if task.get("operation") == "resize":
                body.update({"operation": "resize", "previous_quota_bytes": task["previous_quota_bytes"]})
            result = self.service.provision(body)
        except Conflict as error:
            result = self._fail(task, "BINDING_CONFLICT", str(error))
        except model.RequestError as error:
            result = self._fail(task, "INVALID_REQUEST", str(error))
        except ProvisioningError as error:
            result = self._fail(task, "STORAGE_UNAVAILABLE", str(error))
        # The lease may have expired while the executor worked. Reporting now
        # would be rejected as stale; leave the task to be re-leased and let the
        # idempotent executor return the same binding on the next attempt.
        if not self._lease_live(task):
            return False
        payload = self.payload(task, result)
        level = {"task_id": task["task_id"], "attempt": task["attempt"], "lease_id": task["lease_id"],
                 "state": payload["status"], "leased_until": task["leased_until"]}
        self.state.save(level)
        self.report(payload)
        return True

    def run_once(self):
        self.flush_outbox()
        raw = self.claim()
        if raw is None:
            return 0
        return 1 if self.handle(raw) else 0

    def serve(self, once=False):
        backoff = max(self.config["runner"]["pollSeconds"], 2)
        while True:
            try:
                processed = self.run_once()
                backoff = max(self.config["runner"]["pollSeconds"], 2)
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
    return Runner(config, service).serve(once=once)

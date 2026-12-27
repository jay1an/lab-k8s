#!/usr/bin/env python3
"""Round-four end-to-end: public session -> admin Home request -> Runtime
NamespaceReady -> claim -> execute -> report -> public Home Ready.

Real lab-policy binary and PostgreSQL; Kubernetes and kernel quota are fakes.
SQL is used for assertions and controlled fault injection only.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "tests"))
from fakes import FakeKube, FakeQuota, LocalTree, executor_directory, platform_config  # noqa: E402
from lab_storage import config as config_module, model, provisioner, runner  # noqa: E402

PUBLIC = os.environ["LAB_POLICY_PUBLIC_URL"]
INTERNAL = os.environ["LAB_POLICY_INTERNAL_URL"]
STORAGE = os.environ["LAB_POLICY_STORAGE_TOKEN"]
RUNTIME = os.environ["LAB_POLICY_RUNTIME_TOKEN"]
ADMIN = os.environ["ADMIN_ID"]
USER = os.environ["USER_ID"]
USER2 = os.environ["USER2_ID"]
PG = os.environ["PG_BIN"]
PG_PORT = os.environ["PG_PORT"]
PG_DB = os.environ["PG_DB"]
CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:300]})
    print(("OK   " if ok else "FAIL ") + name + " :: " + str(detail)[:200], file=sys.stderr, flush=True)


def sql(statement):
    return subprocess.run([PG + "/psql", "-h", "127.0.0.1", "-p", PG_PORT, "-U", "labpolicy",
                           "-d", PG_DB, "-tAc", statement], capture_output=True, text=True,
                          check=True).stdout.strip()


def call(url, body=None, token=None, session=None, method="POST"):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    if token:
        request.add_header("Authorization", "Bearer " + token)
    if session:
        request.add_header("Coder-Session-Token", session)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=30) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def home(user):
    return call(PUBLIC + "/admin/users/" + user + "/home", None, session="admin-session", method="GET")


def namespace_ready(user, revision=1):
    return call(INTERNAL + "/internal/v1/runtime/namespaces",
                {"statuses": [{"user_id": user, "namespace": model.namespace_for(user),
                               "ready": True, "applied": 3, "revision": revision}]}, token=RUNTIME)


def claim(worker):
    status, body = call(INTERNAL + "/internal/v1/storage/tasks/claim", {"worker_id": worker, "wait_seconds": 0}, token=STORAGE)
    return body.get("task")


def report(task, **overrides):
    payload = {
        "task_id": task["task_id"], "coder_user_id": task["coder_user_id"],
        "namespace": task["namespace"], "attempt": task["attempt"], "lease_id": task["lease_id"],
        "worker_id": task["worker_id"], "leased_until": task["leased_until"], "status": "READY",
        "claim": model.claim_for(task["coder_user_id"]),
        "volume": "lab-home-" + model.id32(task["coder_user_id"]),
        "uid": 10001, "gid": 10001, "project_id": 100001,
        "hard_limit_bytes": task["quota_bytes"], "enforce": "project-quota",
        "namespace_ready": True, "home_ready": True, "export_verified": True, "export_state": "STATIC",
    }
    payload.update(overrides)
    return call(INTERNAL + "/internal/v1/storage/tasks/" + task["task_id"] + "/report", payload, token=STORAGE)


def main():
    if directory := os.environ.get("LAB_REVIEW_STORAGE_DIR"):
        return run(directory)
    with executor_directory() as directory:
        return run(directory)


def run(storage_dir):
    # 0. Real public sessions create the subjects (no SQL seeding).
    check("admin session resolves", call(PUBLIC + "/me", None, session="admin-session", method="GET")[0] == 200)
    status, member = call(PUBLIC + "/me", None, session="user-session", method="GET")
    check("member session resolves independently", status == 200 and member.get("subject", {}).get("coder_user_id") == USER and not member.get("subject", {}).get("is_admin"))

    # 1. Public admin opens Home; the task must be really queued.
    status, body = call(PUBLIC + "/admin/users/" + USER + "/home", {"requested_bytes": 33554432}, session="admin-session")
    check("admin home request accepted", 200 <= status < 300, body)
    check("storage_tasks row created", sql("SELECT count(*) FROM storage_tasks WHERE coder_user_id='%s'" % USER) == "1")
    task_id = sql("SELECT task_id FROM storage_tasks WHERE coder_user_id='%s'" % USER)
    if not task_id:
        print(json.dumps({"version": 1, "checks": CHECKS, "ok": False}), flush=True)
        return 1
    check("home points at queued task",
          sql("SELECT provision_task_id FROM homes WHERE coder_user_id='%s'" % USER) == task_id)
    status, body = home(USER)
    check("public home is provisioning", status == 200 and body.get("status") == "PROVISIONING", body)

    # 2. Retry returns the same task.
    call(PUBLIC + "/admin/users/" + USER + "/home", {"requested_bytes": 33554432}, session="admin-session")
    check("retry reuses the task", sql("SELECT count(*) FROM storage_tasks WHERE coder_user_id='%s'" % USER) == "1")

    # 3. Claim is gated on NamespaceReady.
    check("claim gated before namespace", claim("worker-before") is None)

    # 4. Runtime reports NamespaceReady, then the real runner executes.
    status, body = namespace_ready(USER)
    check("namespace ready accepted", status == 202 and body.get("accepted") == 1 and body.get("rejected") == 0, body)
    config = config_module.validate(platform_config(storage_dir))
    config["runner"]["endpoint"] = INTERNAL
    config["runner"]["runnerId"] = "worker-r4"
    Path(config["runner"]["tokenFile"]).write_text(STORAGE + "\n")
    os.chmod(config["runner"]["tokenFile"], 0o600)
    kube = FakeKube()
    kube.namespaces[model.namespace_for(USER)] = USER
    service = provisioner.Provisioner(config, FakeQuota(), LocalTree(), kube, sleep=lambda _: None)
    task_runner = runner.Runner(config, service, sleep=lambda _: None)
    check("runner processed one task", task_runner.run_once() == 1)
    check("W2 accepted the full report", (task_runner.last_response or {}).get("status") == "READY",
          task_runner.last_response)
    status, body = home(USER)
    check("public home is ready", status == 200 and body.get("status") == "READY", body)
    identity = body.get("backend", {})
    check("public home carries identity",
          identity.get("volume_name") == "lab-home-" + model.id32(USER) and (identity.get("uid") or 0) >= 10000, body)
    check("home limit persisted", sql("SELECT hard_limit_bytes FROM homes WHERE coder_user_id='%s'" % USER) == "33554432")
    check("task ready", sql("SELECT status FROM storage_tasks WHERE task_id='%s'" % task_id) == "READY")

    # 5. Replaying the identical report is idempotent.
    stored = json.loads(sql("SELECT receipt FROM storage_tasks WHERE task_id='%s'" % task_id))
    status, body = call(INTERNAL + "/internal/v1/storage/tasks/" + task_id + "/report", stored, token=STORAGE)
    check("identical report replay accepted", status == 200, body)

    # 6. Incomplete proof is rejected.
    status, body = call(INTERNAL + "/internal/v1/storage/tasks/" + task_id + "/report",
                        {"status": "READY", "hard_limit_bytes": 33554432, "enforce": "project-quota"}, token=STORAGE)
    check("incomplete READY rejected", status >= 400, body)

    # 7. Stale lease: a newer claim takes over; the old lease cannot report.
    # Controlled fault injection for lease fencing: queue a new task for the
    # same account and make it current, without claiming a second public flow.
    stale_task = "aaaaaaaa-0000-4000-8000-000000000099"
    sql("INSERT INTO storage_tasks (task_id,coder_user_id,namespace,quota_bytes,status) VALUES "
        "('%s','%s','%s',33554432,'PENDING')" % (stale_task, USER, model.namespace_for(USER)))
    sql("UPDATE homes SET status='PROVISIONING', provision_task_id='%s' WHERE coder_user_id='%s'" % (stale_task, USER))
    namespace_ready(USER)
    first = claim("worker-a")
    check("first lease issued", first is not None and first.get("lease_id"))
    sql("UPDATE storage_tasks SET lease_until=now() - interval '1 minute' WHERE task_id='%s'" % stale_task)
    second = claim("worker-b")
    check("second lease issued", second is not None and second.get("attempt") == first["attempt"] + 1)
    status, body = report(first, uid=identity["uid"], gid=identity["gid"], project_id=identity["project_id"])
    check("stale lease rejected", status == 409, body)
    status, body = report(second, uid=identity["uid"], gid=identity["gid"], project_id=identity["project_id"])
    check("current lease accepted", status == 200, body)

    # 8. Empty queue.
    check("empty queue", claim("worker-c") is None)

    result = {"version": 1, "checks": CHECKS, "ok": all(item["ok"] for item in CHECKS)}
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

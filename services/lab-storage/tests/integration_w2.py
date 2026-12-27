#!/usr/bin/env python3
"""Real W1 runner against the real W2 service and PostgreSQL.

Run via scripts/w2-integration.sh, which builds and starts lab-policy and seeds
the task rows. Kubernetes and the kernel quota are explicit fakes, so this is a
cross-service HTTP/DB test, not a cluster e2e.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "tests"))

from fakes import FakeKube, FakeQuota, LocalTree, executor_directory, platform_config  # noqa: E402
from lab_storage import config as config_module, model, provisioner, runner  # noqa: E402

URL = os.environ["LAB_POLICY_INTERNAL_URL"]
TOKEN = os.environ["LAB_POLICY_STORAGE_TOKEN"]
TASKS = {key: os.environ[key] for key in ("TASK1", "TASK2", "TASK3")}
USERS = {key: os.environ[key] for key in ("USER1", "USER2", "USER3")}
PG = os.environ.get("PG_BIN", "/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin")
PG_PORT = os.environ.get("PG_PORT", "55432")
PG_DB = os.environ.get("PG_DB", "labpolicy_w1r3")
CHECKS = []


def check(name, condition, detail=""):
    CHECKS.append({"name": name, "ok": bool(condition), "detail": detail})
    if not condition:
        print(json.dumps({"failed": name, "detail": detail}, indent=2), file=sys.stderr)


def sql(statement):
    return subprocess.run([PG + "/psql", "-h", "127.0.0.1", "-p", PG_PORT, "-U", "labpolicy",
                           "-d", PG_DB, "-tAc", statement], capture_output=True, text=True, check=True).stdout.strip()


def main():
    with executor_directory() as directory:
        return run(directory)


def run(storage_dir):
    config = config_module.validate(platform_config(storage_dir))
    config["runner"]["endpoint"] = URL
    Path(config["runner"]["tokenFile"]).write_text(TOKEN + "\n")
    os.chmod(config["runner"]["tokenFile"], 0o600)
    kube = FakeKube()
    kube.namespaces[model.namespace_for(USERS["USER1"])] = USERS["USER1"]
    service = provisioner.Provisioner(config, FakeQuota(), LocalTree(), kube, sleep=lambda _: None)
    task_runner = runner.Runner(config, service, sleep=lambda _: None)

    # 1. claim -> execute -> report through the real W2 service
    check("first claim processed", task_runner.run_once() == 1)
    check("W2 accepted READY", (task_runner.last_response or {}).get("status") == "READY",
          json.dumps(task_runner.last_response)[:300])
    check("W2 stored the hard limit",
          sql("SELECT hard_limit_bytes FROM homes WHERE coder_user_id='%s'" % USERS["USER1"]) == "33554432")
    check("W2 task is READY",
          sql("SELECT status FROM storage_tasks WHERE task_id='%s'" % TASKS["TASK1"]) == "READY")
    check("flat report has no nested binding",
          "binding" not in json.dumps(task_runner.last_response))
    creates = list(kube.creates)

    # 2. duplicate delivery after a lost report: W2 task is reset to PENDING
    sql("UPDATE storage_tasks SET status='PENDING', lease_until=NULL, created_at=now() - interval '25 seconds' "
        "WHERE task_id='%s'" % TASKS["TASK1"])
    check("duplicate claim processed", task_runner.run_once() == 1)
    claim = sql("SELECT volume_name FROM homes WHERE coder_user_id='%s'" % USERS["USER1"])
    check("same volume after redelivery", claim == "lab-home-" + model.id32(USERS["USER1"]), claim)
    check("no duplicate Kubernetes objects", kube.creates == creates)

    # 3. namespace-not-ready: claim is consumed but nothing is reported
    sql("""INSERT INTO storage_tasks (task_id, coder_user_id, namespace, quota_bytes, status, attempt, created_at)
           VALUES ('%s','%s','%s',33554432,'PENDING',0,now() - interval '20 seconds') ON CONFLICT DO NOTHING"""
        % (TASKS["TASK2"], USERS["USER2"], model.namespace_for(USERS["USER2"])))
    check("not-ready task skipped without a report", task_runner.run_once() == 0)
    check("task2 still open in W2",
          sql("SELECT status FROM storage_tasks WHERE task_id='%s'" % TASKS["TASK2"]) == "LEASED")
    sql("UPDATE storage_tasks SET lease_until=now() - interval '1 minute' WHERE task_id='%s'" % TASKS["TASK2"])
    kube.namespaces[model.namespace_for(USERS["USER2"])] = USERS["USER2"]
    check("retry after namespace ready", task_runner.run_once() == 1)
    check("task2 READY after retry",
          sql("SELECT status FROM storage_tasks WHERE task_id='%s'" % TASKS["TASK2"]) == "READY")

    # 4. expired lease: W2 must re-lease a LEASED task whose lease is in the past
    sql("""INSERT INTO storage_tasks (task_id, coder_user_id, namespace, quota_bytes, status, attempt, lease_until, created_at)
           VALUES ('%s','%s','%s',33554432,'LEASED',1,now() - interval '10 minutes',now() - interval '15 seconds')
           ON CONFLICT DO NOTHING"""
        % (TASKS["TASK3"], USERS["USER3"], model.namespace_for(USERS["USER3"])))
    kube.namespaces[model.namespace_for(USERS["USER3"])] = USERS["USER3"]
    check("expired-lease task claimed", task_runner.run_once() == 1)
    check("expired-lease task READY",
          sql("SELECT status FROM storage_tasks WHERE task_id='%s'" % TASKS["TASK3"]) == "READY")
    check("attempt advanced for expired lease",
          int(sql("SELECT attempt FROM storage_tasks WHERE task_id='%s'" % TASKS["TASK3"])) >= 2)

    # 5. empty queue
    check("empty queue", task_runner.run_once() == 0)

    report = {"version": 1, "checks": CHECKS, "ok": all(item["ok"] for item in CHECKS)}
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

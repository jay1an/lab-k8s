#!/usr/bin/env python3
"""Review only R34's new migration chain in owned, loopback-only databases."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[2]
GO = "/home/jay1an/coder/tools/go/bin/go"


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--w2", type=Path, default=Path("/home/jay1an/coder/worktrees/w2-round6-auth-evidence"))
    parser.add_argument("--w3", type=Path, default=Path("/home/jay1an/coder/worktrees/w3-round6-joint"))
    args = parser.parse_args()
    source = args.w2 / "services/lab-policy"
    out = ROOT / "target/review-r34-migration"
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    spec = importlib.util.spec_from_file_location("r34_private_pg", ROOT / "scripts/review/r25-regressions/run-policy.py")
    pg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pg)
    overlay = out / "overlay.json"
    overlay.write_text(json.dumps({"Replace": {
        str(source / "internal/store/coordinator_r34_review_test.go"):
            str(ROOT / "scripts/review/fixtures/r34-home-migration_test.go")}}))
    environment = {**os.environ, "GOTOOLCHAIN": "local", "GOPROXY": "off"}
    binary = out / "home-migrate"
    subprocess.run([GO, "build", "-o", str(binary), "./cmd/lab-policy-home-migrate"],
                   cwd=source, env=environment, check=True, capture_output=True, timeout=60)
    results = []

    with pg.isolated_postgres(out) as (base, env):
        databases = []

        def sql(database, statement):
            return subprocess.run([str(pg.PG), base + database + "?sslmode=disable", "-v", "ON_ERROR_STOP=1", "-tAc", statement],
                                  env=env, check=True, capture_output=True, text=True, timeout=15).stdout.strip()

        def create():
            database = "r34_review_" + uuid.uuid4().hex[:12]
            sql("postgres", "CREATE DATABASE " + database)
            databases.append(database)
            return database

        def suite(pattern, name, test_env):
            p = subprocess.run([GO, "test", "-json", "-overlay=" + str(overlay), "./internal/store",
                                "-run", pattern, "-count=1", "-timeout=40s"],
                               cwd=source, env=test_env, capture_output=True, text=True, timeout=60)
            (out / (name + ".log")).write_text(p.stdout + p.stderr)
            cases = []
            for line in p.stdout.splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("Test") and event.get("Action") in ("pass", "fail", "skip"):
                    cases.append({"name": event["Test"], "result": event["Action"]})
            if not cases:
                raise RuntimeError("no R34 tests executed: " + (p.stdout + p.stderr)[-1000:])
            results.append({"name": name, "passed": p.returncode == 0 and all(c["result"] == "pass" for c in cases), "cases": cases})
            print(json.dumps(results[-1]), flush=True)

        try:
            database = create()
            capture = out / "capture-private.json"
            if capture.exists():
                capture.unlink()
            test_env = {**env, **environment, "LAB_POLICY_TEST_DSN": base + database + "?sslmode=disable",
                        "R34_REVIEW_CAPTURE": str(capture)}
            suite("^TestR34", "worker-original", test_env)
            suite("^TestCoordinatorR34", "coordinator-new-chain", test_env)
            if capture.exists():
                info = json.loads(capture.read_text())
                status = subprocess.run([str(binary), "status", "--owner", info["owner"]],
                                        env={**test_env, "LAB_POLICY_DATABASE_URL": info["dsn"]},
                                        capture_output=True, text=True, timeout=15)
                adapter = subprocess.run(["python3", str(args.w3 / "deploy/candidate-artifacts/legacy-nas-r34/w2_adapter.py")],
                                         input=status.stdout, capture_output=True, text=True, timeout=10)
                results.append({"name": "actual-W2-status-to-W3-adapter", "passed": status.returncode == adapter.returncode == 0,
                                "producer_exit": status.returncode, "adapter_exit": adapter.returncode,
                                "adapter_error": adapter.stderr.strip()})
                print(json.dumps(results[-1]), flush=True)
            else:
                results.append({"name": "actual-W2-status-to-W3-adapter", "passed": False, "reason": "no checkpoint capture"})

            readonly = create()
            before = int(sql(readonly, "SELECT count(*) FROM pg_tables WHERE schemaname='public'"))
            plan = subprocess.run([str(binary), "plan", "--owner", str(uuid.uuid4())],
                                  env={**test_env, "LAB_POLICY_DATABASE_URL": base + readonly + "?sslmode=disable"},
                                  capture_output=True, text=True, timeout=20)
            after = int(sql(readonly, "SELECT count(*) FROM pg_tables WHERE schemaname='public'"))
            results.append({"name": "plan-is-readonly-on-unprepared-database", "passed": before == after,
                            "table_count_before": before, "table_count_after": after, "plan_exit": plan.returncode})
            print(json.dumps(results[-1]), flush=True)
        finally:
            for database in reversed(databases):
                sql("postgres", "DROP DATABASE " + database + " WITH (FORCE)")
            if (out / "capture-private.json").exists():
                (out / "capture-private.json").unlink()

    report = {"synthetic_only": True, "cluster_writes": False, "results": results,
              "passed": sum(r["passed"] for r in results), "failed": sum(not r["passed"] for r in results)}
    (out / "review.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"passed": report["passed"], "failed": report["failed"]}))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Run only the GPU pilot's existing Policy targets in a private PostgreSQL."""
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("/home/jay1an/coder/worktrees/w2-round6-auth-evidence"))
    args = parser.parse_args()
    out = ROOT / "target/review-r33-policy"
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location("r33_private_pg", ROOT / "scripts/review/r25-regressions/run-policy.py")
    pg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pg)
    results = []

    def run(package, pattern, env, name):
        process = subprocess.run([GO, "test", "-json", package, "-run", pattern, "-count=1", "-timeout=40s"],
                                 cwd=args.source / "services/lab-policy", env=env,
                                 capture_output=True, text=True, timeout=55)
        (out / (name + ".log")).write_text(process.stdout + process.stderr)
        cases = []
        for line in process.stdout.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("Test") and event.get("Action") in ("pass", "fail", "skip"):
                cases.append({"name": event["Test"], "result": event["Action"]})
        passed = process.returncode == 0 and bool(cases) and all(case["result"] == "pass" for case in cases)
        results.append({"suite": name, "passed": passed, "cases": cases})
        print(json.dumps(results[-1]), flush=True)

    with pg.isolated_postgres(out) as (base, environment):
        database = "r33_review_" + uuid.uuid4().hex[:12]

        def sql(statement):
            subprocess.run([str(pg.PG), base + "postgres?sslmode=disable", "-v", "ON_ERROR_STOP=1", "-tAc", statement],
                           env=environment, check=True, capture_output=True, timeout=15)

        sql("CREATE DATABASE " + database)
        try:
            env = {**environment, "LAB_POLICY_TEST_DSN": base + database + "?sslmode=disable",
                   "GOTOOLCHAIN": "local", "GOPROXY": "off"}
            run("./internal/store", "^(TestR33SingleT4RejectsForgedTypeCountAndStaleInventory|TestGPUInventoryOneCardTwoUsersAtomically|TestGPUInventoryReplayAndUnknownCapacity)$", env, "store")
            run("./internal/httpapi", "^TestR15KGPUTypeRequestAndApproval$", env, "request-approve-http")
            run("./cmd/lab-policy-helper", "^TestHelperMapsGPUObjectToStrings$", env, "helper")
        finally:
            sql("DROP DATABASE " + database + " WITH (FORCE)")
    report = {"synthetic_GPU": True, "real_business_database": False, "results": results,
              "passed": sum(row["passed"] for row in results), "failed": sum(not row["passed"] for row in results)}
    (out / "review.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"passed": report["passed"], "failed": report["failed"]}))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())

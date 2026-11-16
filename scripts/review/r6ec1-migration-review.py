#!/usr/bin/env python3
"""Inspect actual C1 migration ordering and full owned-database relationships."""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from unittest import mock
import uuid

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker-script", type=Path, default=ROOT / "services/lab-policy/scripts/experiment/auth5_migration.py")
    args = parser.parse_args()
    source = args.worker_script.resolve()
    out = ROOT / "target/review-round6-auth-finish" / ("c1-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, mode=0o700)
    sys.path.insert(0, str(source.parent))
    spec = importlib.util.spec_from_file_location("submitted_migration", source)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    worker.A.OUT, worker.A.ROOT = out, ROOT
    worker.A.DSN_BASE = "postgres://labpolicy@127.0.0.1:55432"
    os.environ["JAVA_OPTS_KC_HEAP"] = "-Xms128m -Xmx768m"
    original_psql, original_start = worker.A.psql, worker.A.start_coderd
    original_record, original_popen = worker.record, subprocess.Popen
    created, processes, observations, state = set(), [], [], {"constraint_removed": False}

    def observe(name, passed, **evidence):
        observations.append({"case": name, "passed": bool(passed), "evidence": evidence})

    def psql_capture(dsn, sql):
        if "UPDATE users SET email=" in sql and "email=''" not in sql:
            live = sum(proc.poll() is None for proc in worker.A.PROCESSES)
            observe("email-metadata-update-is-offline", live == 0, live_owned_coder_processes=live)
        result = original_psql(dsn, sql)
        match = re.fullmatch(r"CREATE DATABASE (auth5mig_[cp]_[0-9a-f]{6})", sql)
        if match:
            db = match.group(1)
            created.add(db)
            state["coder_db" if "_c_" in db else "policy_db"] = db
        if sql == "ALTER TABLE users DROP CONSTRAINT users_email_not_empty":
            state["constraint_removed"] = True
        if sql.startswith("ALTER TABLE users ADD CONSTRAINT users_email_not_empty"):
            state["constraint_removed"] = False
        return result

    def start_capture(*a, **kw):
        observe("official-coder-starts-with-required-constraint", not state["constraint_removed"])
        return original_start(*a, **kw)

    def popen_capture(argv, *a, **kw):
        proc = original_popen(argv, *a, **kw)
        if isinstance(argv, list) and (str(argv[0]) == str(worker.A.CODER_BIN) or str(argv[0]).endswith("/kc/bin/kc.sh")):
            processes.append(proc)
        return proc

    def dataset():
        result = {}
        selections = {
            "subjects": "SELECT * FROM subjects", "homes": "SELECT * FROM homes",
            "bindings": "SELECT * FROM workspace_bindings", "reservations": "SELECT * FROM reservations",
            "coder_users": "SELECT id,username FROM users",
            "coder_workspaces": "SELECT id,owner_id,template_id FROM workspaces",
            "coder_builds": "SELECT id,workspace_id,template_version_id,job_id,initiator_id FROM workspace_builds",
            "coder_parameters": "SELECT workspace_build_id,name,value FROM workspace_build_parameters",
        }
        for name, select in selections.items():
            db = state["coder_db" if name.startswith("coder_") else "policy_db"]
            query = "SELECT COALESCE(jsonb_agg(to_jsonb(q) ORDER BY to_jsonb(q)::text),'[]'::jsonb) FROM (" + select + ") q"
            result[name] = json.loads(original_psql(worker.A.DSN_BASE + "/" + db + "?sslmode=disable", query))
        return result

    def save_private(name, value):
        with os.fdopen(os.open(out / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            json.dump(value, stream, indent=2)

    def record_capture(name, passed, evidence):
        original_record(name, passed, evidence)
        if name == "C1-baseline-has-real-data":
            state["before"] = dataset()
            save_private("independent-baseline.json", state["before"])
            rows = state["before"]
            observe("before-migration-has-real-nonempty-data", len(rows["coder_workspaces"]) >= 2 and len(rows["coder_builds"]) >= 2 and len(rows["coder_parameters"]) >= 2 and len(rows["homes"]) == 2 and len(rows["bindings"]) == 2)
            observe("home-claim-is-populated-in-binding-fixture", all(
                row.get("home_claim") == "home-" + row["coder_user_id"].replace("-", "") and
                row.get("owner_label") == row["coder_user_id"] and
                row.get("namespace") == "coder-u-" + row["coder_user_id"] for row in rows["bindings"]),
                empty_home_claims=sum(not row.get("home_claim") for row in rows["bindings"]))
        if name == "C1-no-duplicate-account":
            after = dataset()
            state["after"] = after
            save_private("independent-after.json", after)
            for key, before in state["before"].items():
                observe("full-" + key + "-unchanged", before == after[key], before_rows=len(before), after_rows=len(after[key]))

    worker.A.psql, worker.A.start_coderd, worker.record = psql_capture, start_capture, record_capture
    code, error = None, None
    with os.fdopen(os.open(out / "private-run.log", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as log:
        try:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log), mock.patch.object(subprocess, "Popen", side_effect=popen_capture):
                code = worker.main()
        except Exception as exc:
            error = type(exc).__name__
    fallback = False
    for proc in processes:
        if proc.poll() is None:
            fallback = True
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
    for db in created:
        present = original_psql(worker.A.DSN_BASE + "/postgres?sslmode=disable", "SELECT EXISTS (SELECT 1 FROM pg_database WHERE datname='" + db + "')") == "t"
        if present:
            fallback = True
            original_psql(worker.A.DSN_BASE + "/postgres?sslmode=disable", "DROP DATABASE " + db + " WITH (FORCE)")
    if code == 0 and state.get("after"):
        def canonical(rows):
            return sorted(json.dumps(json.loads(row) if isinstance(row, str) else row, sort_keys=True) for row in rows)

        for name, snapshot_name in (("baseline", "before"), ("after", "after")):
            path = out / (name + ".json")
            artifact = json.loads(path.read_text()) if path.exists() else {}
            actual = state[snapshot_name]
            policy_matches = all(canonical(artifact.get("policy", {}).get(key, [])) == canonical(actual[actual_key])
                for key, actual_key in (("subjects", "subjects"), ("homes", "homes"), ("workspace_bindings", "bindings"), ("reservations", "reservations")))
            views_match = True
            for key in ("workspace_a", "workspace_b"):
                view = artifact.get(key, {})
                ws = next((row for row in actual["coder_workspaces"] if row["id"] == view.get("id")), {})
                build = next((row for row in actual["coder_builds"] if row["id"] == view.get("build_id")), {})
                params = {row["name"]: row["value"] for row in actual["coder_parameters"] if row["workspace_build_id"] == view.get("build_id")}
                views_match = views_match and bool(ws) and bool(build) and ws.get("owner_id") == view.get("owner_id") and ws.get("template_id") == view.get("template_id") and build.get("workspace_id") == ws.get("id") and build.get("template_version_id") == view.get("template_version_id") and params == view.get("params")
            observe(name + "-artifact-covers-actual-policy-and-both-workspaces", policy_matches and views_match and path.stat().st_mode & 0o777 == 0o600)
    if (out / "keycloak.log").exists():
        mode = (out / "keycloak.log").stat().st_mode & 0o777
        observe("new-keycloak-log-keeps-private-mode", mode == 0o600, mode=oct(mode))
    if (out / "kc").is_dir():
        shutil.rmtree(out / "kc")
    result = {"worker_exit": code, "error_type": error, "worker_passed": sum(row["passed"] for row in worker.RESULTS),
              "worker_failed": sum(not row["passed"] for row in worker.RESULTS), "worker_cases": worker.RESULTS,
              "observations": observations, "coordinator_fallback_cleanup": fallback,
              "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "product_source_changed": False, "out": str(out)}
    save_private("review.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "worker_cases"}, indent=2))
    return 0 if code == 0 and error is None and not fallback and all(row["passed"] for row in observations) else 1


if __name__ == "__main__":
    raise SystemExit(main())

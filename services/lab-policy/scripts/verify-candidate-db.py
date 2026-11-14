#!/usr/bin/env python3
"""Compare a restored Lab Policy database with its source by immutable identity.

Row counts are not enough: account UUIDs, home bindings, workspace revisions,
reservations, grants and template mappings must all survive a restore. The tool
only reads both databases and never raises counts to make a comparison pass.

  SOURCE_DSN=... TARGET_DSN=... python3 verify-candidate-db.py
  python3 verify-candidate-db.py --self-test
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

QUERIES = {
    "subjects": "SELECT coder_user_id::text, username, tier, is_admin, status FROM subjects ORDER BY 1",
    "homes": "SELECT coder_user_id::text, status, hard_limit_bytes, uid, gid, project_id, volume_name FROM homes ORDER BY 1",
    "bindings": "SELECT workspace_id::text, spec_revision, coder_user_id::text, build_id::text, reservation_id::text, namespace, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, scratch_bytes FROM workspace_bindings ORDER BY 1,2",
    "reservations": "SELECT id::text, workspace_id::text, spec_revision, state, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, scratch_bytes FROM reservations ORDER BY 1",
    "grants": "SELECT id::text, subject_id::text, pool_id, valid_from, valid_until, uses_consumed, revoked_at FROM grants ORDER BY 1",
    "template_map": "SELECT template_id::text, pool_id FROM pool_templates ORDER BY 1",
    "ledger": "SELECT coder_user_id::text, used_cpu, used_memory, used_gpu_standard, used_gpu_premium, used_workspaces, reserved_cpu, reserved_memory FROM ledger ORDER BY 1",
}


def run_psql(dsn, sql):
    from urllib.parse import urlparse
    u = urlparse(dsn)
    cmd = ["psql", "-h", u.hostname or "127.0.0.1", "-p", str(u.port or 5432),
           "-U", u.username or "labpolicy", "-d", (u.path or "/postgres").lstrip("/"),
           "-tA", "-F", "\t", "-c", sql]
    out = subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ))
    if out.returncode != 0:
        raise SystemExit(f"psql failed for {u.path}: {out.stderr.strip()}")
    rows = []
    for line in out.stdout.splitlines():
        if line == "":
            continue
        rows.append(line.split("\t"))
    return rows


def snapshot(dsn):
    return {name: run_psql(dsn, sql) for name, sql in QUERIES.items()}


def compare(source, target):
    problems = []
    for table, rows in source.items():
        other = target.get(table, [])
        if rows == other:
            continue
        key = {tuple(r): i for i, r in enumerate(other)}
        missing = [r for r in rows if tuple(r) not in key]
        extra = [r for r in other if tuple(r) not in {tuple(x) for x in rows}]
        problems.append({"table": table, "source_rows": len(rows), "target_rows": len(other),
                         "missing_in_target": missing[:5], "extra_in_target": extra[:5]})
    return problems


def dsn_for(db):
    base = os.environ.get("PG_DSN_BASE", "postgres://labpolicy@127.0.0.1:55432")
    return base.rstrip("/") + "/" + db + "?sslmode=disable"


def apply_migrations(db):
    from urllib.parse import urlparse
    u = urlparse(dsn_for(db))
    env = dict(os.environ)
    for path in sorted((Path(__file__).resolve().parents[1] / "migrations").glob("*.sql")):
        cmd = ["psql", "-h", u.hostname, "-p", str(u.port or 5432), "-U", u.username,
               "-d", db, "-v", "ON_ERROR_STOP=1", "-f", str(path)]
        out = subprocess.run(cmd, capture_output=True, text=True, env=env)
        if out.returncode != 0:
            raise SystemExit(f"migration {path.name} failed: {out.stderr.strip()}")


SEED_SQL = """
INSERT INTO subjects (coder_user_id, username, tier, is_admin, status)
VALUES ('11111111-1111-4111-8111-111111111111','alice','basic',false,'active');
INSERT INTO homes (coder_user_id, status, hard_limit_bytes, uid, gid, project_id, volume_name)
VALUES ('11111111-1111-4111-8111-111111111111','READY',10737418240,10001,10001,42,'home-11111111111141118111111111111111');
INSERT INTO resource_pools (id, display_name) VALUES ('cpu','CPU Pool');
INSERT INTO pool_templates (template_id, pool_id) VALUES ('22222222-2222-4222-8222-222222222222','cpu');
INSERT INTO reservations (id, subject_id, workspace_id, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, scratch_bytes, state, build_intent_id, created_at, expires_at, build_id, spec_revision)
VALUES ('33333333-3333-4333-8333-333333333333','11111111-1111-4111-8111-111111111111','44444444-4444-4444-8444-444444444444','cpu',1000,1073741824,0,0,0,'COMMITTED',gen_random_uuid(),now(),now()+interval '10 minutes','55555555-5555-4555-8555-555555555555',1);
INSERT INTO workspace_bindings (workspace_id, coder_user_id, template_id, template_version_id, namespace, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, scratch_bytes, reservation_id, build_id, spec_revision)
VALUES ('44444444-4444-4444-8444-444444444444','11111111-1111-4111-8111-111111111111','22222222-2222-4222-8222-222222222222','66666666-6666-4666-8666-666666666666','coder-u-11111111-1111-4111-8111-111111111111','cpu',1000,1073741824,0,0,0,'33333333-3333-4333-8333-333333333333','55555555-5555-4555-8555-555555555555',1);
INSERT INTO ledger (coder_user_id, used_cpu, used_memory, used_workspaces, revision) VALUES ('11111111-1111-4111-8111-111111111111',1000,1073741824,1,7);
"""


def self_test():
    db1, db2 = "r6src_pl", "r6dst_pl"
    for db in (db1, db2):
        run_psql(dsn_for("postgres"), f"DROP DATABASE IF EXISTS {db}")
        run_psql(dsn_for("postgres"), f"CREATE DATABASE {db}")
        apply_migrations(db)
        run_psql(dsn_for(db), SEED_SQL)
    problems = compare(snapshot(dsn_for(db1)), snapshot(dsn_for(db2)))
    if problems:
        print(json.dumps(problems, indent=2))
        return 1
    # A changed immutable id must be detected.
    run_psql(dsn_for(db2), "UPDATE homes SET uid = 10002 WHERE coder_user_id='11111111-1111-4111-8111-111111111111'")
    problems = compare(snapshot(dsn_for(db1)), snapshot(dsn_for(db2)))
    ok = any(p["table"] == "homes" for p in problems)
    print("self-test:", "detected drift" if ok else "FAILED to detect drift")
    return 0 if ok else 1


def main():
    if "--self-test" in sys.argv:
        return self_test()
    src = os.environ.get("SOURCE_DSN")
    dst = os.environ.get("TARGET_DSN")
    if not src or not dst:
        sys.exit("SOURCE_DSN and TARGET_DSN are required (or use --self-test)")
    problems = compare(snapshot(src), snapshot(dst))
    if problems:
        print(json.dumps({"ok": False, "problems": problems}, indent=2))
        return 1
    print(json.dumps({"ok": True, "tables": list(QUERIES)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

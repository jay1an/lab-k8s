#!/usr/bin/env python3
"""Compare a restored Lab Policy database with its source by full row identity.

Every column of the tables below is compared as canonical JSON, so a changed
UID, project, template, reservation, grant or ledger counter is detected even
when the row count is unchanged. Credentials are never printed.

  SOURCE_DSN=... TARGET_DSN=... python3 verify-candidate-db.py
  python3 verify-candidate-db.py --self-test
"""
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse

TABLES = [
    "subjects", "platform_admins", "budgets", "ledger", "homes",
    "workspace_bindings", "reservations", "grants", "pool_templates",
    "audit_events", "namespace_status",
]


def psql(dsn, sql, db=None):
    u = urlparse(dsn)
    target = db or (u.path or "/postgres").lstrip("/")
    cmd = ["psql", "-h", u.hostname or "127.0.0.1", "-p", str(u.port or 5432),
           "-U", u.username or "labpolicy", "-d", target, "-v", "ON_ERROR_STOP=1",
           "-tA", "-c", sql]
    out = subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ))
    if out.returncode != 0:
        # Keep the message but strip a possible DSN from it.
        msg = out.stderr.strip().replace(dsn, "<dsn>")
        raise SystemExit(f"psql failed on {target}: {msg}")
    return out.stdout


def dump(dsn):
    result = {}
    for table in TABLES:
        # to_jsonb includes every column, so no schema list can drift.
        # Restore timestamps are expected to move; identity fields are not.
        sql = ("SELECT (to_jsonb(t) - 'created_at' - 'updated_at' - 'occurred_at'"
               f" - 'observed_at' - 'registered_at')::text FROM {table} AS t")
        rows = [line for line in psql(dsn, sql).splitlines() if line]
        result[table] = sorted(rows)
    return result


def compare(source, target):
    problems = []
    for table, rows in source.items():
        other = target.get(table, [])
        if rows == other:
            continue
        missing = [r for r in rows if r not in set(other)]
        extra = [r for r in other if r not in set(rows)]
        problems.append({"table": table, "source_rows": len(rows), "target_rows": len(other),
                         "missing_in_target": missing[:5], "extra_in_target": extra[:5]})
    return problems


def base():
    return os.environ.get("PG_DSN_BASE", "postgres://labpolicy@127.0.0.1:55432")


def dsn_for(db):
    return base().rstrip("/") + "/" + db + "?sslmode=disable"


def admin_dsn():
    # Admin connection only for creating/dropping this test's random databases.
    return base().rstrip("/") + "/postgres?sslmode=disable"


def apply_migrations(db):
    for path in sorted((Path(__file__).resolve().parents[1] / "migrations").glob("*.sql")):
        psql(dsn_for(db), path.read_text())


SEED = """
INSERT INTO subjects (coder_user_id, username, tier, is_admin, status)
VALUES ('11111111-1111-4111-8111-111111111111','alice','basic',false,'active');
INSERT INTO subjects (coder_user_id, username, tier, is_admin, status)
VALUES ('99999999-9999-4999-8999-999999999999','ops','basic',false,'active');
INSERT INTO platform_admins (coder_user_id, source)
VALUES ('99999999-9999-4999-8999-999999999999','bootstrap');
INSERT INTO budgets (coder_user_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium)
VALUES ('99999999-9999-4999-8999-999999999999',8000,17179869184,0,0);
INSERT INTO homes (coder_user_id, status, hard_limit_bytes, uid, gid, project_id, volume_name)
VALUES ('11111111-1111-4111-8111-111111111111','READY',10737418240,10001,10001,42,'home-11111111111141118111111111111111');
INSERT INTO resource_pools (id, display_name) VALUES ('cpu','CPU Pool');
INSERT INTO pool_templates (template_id, pool_id) VALUES ('22222222-2222-4222-8222-222222222222','cpu');
INSERT INTO reservations (id, subject_id, workspace_id, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, scratch_bytes, state, build_intent_id, created_at, expires_at, build_id, spec_revision)
VALUES ('33333333-3333-4333-8333-333333333333','11111111-1111-4111-8111-111111111111','44444444-4444-4444-8444-444444444444','cpu',1000,1073741824,1,0,0,'COMMITTED','77777777-7777-4777-8777-777777777777','2026-11-14T00:00:00Z','2026-11-14T00:10:00Z','55555555-5555-4555-8555-555555555555',1);
INSERT INTO workspace_bindings (workspace_id, coder_user_id, template_id, template_version_id, namespace, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, scratch_bytes, reservation_id, build_id, spec_revision)
VALUES ('44444444-4444-4444-8444-444444444444','11111111-1111-4111-8111-111111111111','22222222-2222-4222-8222-222222222222','66666666-6666-4666-8666-666666666666','coder-u-11111111-1111-4111-8111-111111111111','cpu',1000,1073741824,1,0,0,'33333333-3333-4333-8333-333333333333','55555555-5555-4555-8555-555555555555',1);
INSERT INTO ledger (coder_user_id, used_cpu, used_memory, used_gpu_standard, used_gpu_premium, used_workspaces, reserved_cpu, reserved_memory, reserved_gpu_standard, reserved_gpu_premium, revision)
VALUES ('11111111-1111-4111-8111-111111111111',0,0,0,0,1,0,0,1,0,7);
"""


def self_test():
    src = "r6src_" + uuid.uuid4().hex[:10]
    dst = "r6dst_" + uuid.uuid4().hex[:10]
    created = []
    try:
        for db in (src, dst):
            psql(admin_dsn(), f"CREATE DATABASE {db}")
            created.append(db)
            apply_migrations(db)
            psql(dsn_for(db), SEED)
        if compare(dump(dsn_for(src)), dump(dsn_for(dst))):
            print("self-test: baseline mismatch")
            return 1
        # Same row count, one changed home UID and one ledger counter.
        psql(dsn_for(dst), "UPDATE homes SET uid = 10002 WHERE coder_user_id='11111111-1111-4111-8111-111111111111'")
        psql(dsn_for(dst), "UPDATE ledger SET reserved_gpu_standard = 0")
        problems = compare(dump(dsn_for(src)), dump(dsn_for(dst)))
        tables = sorted({p["table"] for p in problems})
        ok = tables == ["homes", "ledger"]
        print("self-test:", "detected drift in " + ",".join(tables) if ok else f"FAILED {tables}")
        return 0 if ok else 1
    finally:
        for db in created:
            try:
                psql(admin_dsn(), f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
            except SystemExit:
                pass


def main():
    if "--self-test" in sys.argv:
        return self_test()
    src, dst = os.environ.get("SOURCE_DSN"), os.environ.get("TARGET_DSN")
    if not src or not dst:
        sys.exit("SOURCE_DSN and TARGET_DSN are required (or use --self-test)")
    problems = compare(dump(src), dump(dst))
    if problems:
        print(json.dumps({"ok": False, "problems": problems}, indent=2))
        return 1
    print(json.dumps({"ok": True, "tables": TABLES}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

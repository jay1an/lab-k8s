#!/usr/bin/env python3
"""Compare a restored Lab Policy database with its source by full row identity.

Every column is compared through a per-row SHA-256, so a changed UID, template,
reservation, grant, audit or revision is detected without printing any value.
The DSN is passed to psql verbatim, preserving password, TLS and libpq options.

  SOURCE_DSN=... TARGET_DSN=... python3 verify-candidate-db.py
  python3 verify-candidate-db.py --self-test
"""
import hashlib
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse

TABLES = [
    "subjects", "platform_admins", "budgets", "ledger", "homes",
    "workspace_bindings", "reservations", "grants", "resource_pools",
    "pool_templates", "access_requests", "usage_reports", "observations",
    "storage_tasks", "desired_revision", "idempotency_keys", "audit_events",
    "namespace_status",
]


def pg_bin(name):
    base = os.environ.get("PG_BIN")
    return str(Path(base) / name) if base else name


def switch_db(dsn, db):
    u = urlparse(dsn)
    auth = u.username or "labpolicy"
    if u.password:
        auth += ":" + u.password
    host = u.hostname or "127.0.0.1"
    port = u.port or 5432
    query = ("?" + u.query) if u.query else ""
    return f"{u.scheme}://{auth}@{host}:{port}/{db}{query}"


def psql(dsn, sql):
    # Full DSN as one argument keeps password, sslmode, sslrootcert and every
    # other libpq option that a parsed host/port/user would drop.
    out = subprocess.run([pg_bin("psql"), dsn, "-v", "ON_ERROR_STOP=1", "-tA", "-c", sql],
                         capture_output=True, text=True, env=dict(os.environ))
    if out.returncode != 0:
        msg = out.stderr.strip().replace(dsn, "<dsn>")
        raise SystemExit("psql failed: " + msg)
    return out.stdout


def dump(dsn):
    result = {}
    for table in TABLES:
        rows = [line for line in psql(dsn, f"SELECT to_jsonb(t)::text FROM {table} AS t").splitlines() if line]
        # Hash each row: differences stay detectable but no value is echoed.
        result[table] = sorted(hashlib.sha256(r.encode()).hexdigest()[:16] for r in rows)
    return result


def compare(source, target):
    problems = []
    for table, rows in source.items():
        other = target.get(table, [])
        if rows == other:
            continue
        problems.append({
            "table": table,
            "source_rows": len(rows),
            "target_rows": len(other),
            "source_only": [h for h in rows if h not in set(other)][:5],
            "target_only": [h for h in other if h not in set(rows)][:5],
        })
    return problems


def base():
    return os.environ.get("PG_DSN_BASE", "postgres://labpolicy@127.0.0.1:55432/postgres?sslmode=disable")


SEED = (Path(__file__).parent / "verify-seed.sql").read_text()


def load_seed():
    return SEED


def apply_migrations(db):
    for path in sorted((Path(__file__).resolve().parents[1] / "migrations").glob("*.sql")):
        psql(db, path.read_text())


def copy_database(src, dst):
    dump = subprocess.run([pg_bin("pg_dump"), "--no-owner", "--no-privileges", src],
                          capture_output=True, text=True, env=dict(os.environ))
    if dump.returncode != 0:
        raise SystemExit("pg_dump failed: " + dump.stderr.strip().replace(src, "<dsn>"))
    restore = subprocess.run([pg_bin("psql"), dst, "-v", "ON_ERROR_STOP=1", "-q"],
                             input=dump.stdout, capture_output=True, text=True, env=dict(os.environ))
    if restore.returncode != 0:
        raise SystemExit("restore failed: " + restore.stderr.strip().replace(dst, "<dsn>"))


def self_test():
    src_db = "r6src_" + uuid.uuid4().hex[:10]
    dst_db = "r6dst_" + uuid.uuid4().hex[:10]
    admin = switch_db(base(), "postgres")
    created = []
    try:
        for db in (src_db, dst_db):
            psql(admin, f"CREATE DATABASE {db}")
            created.append(db)
        src = switch_db(base(), src_db)
        dst = switch_db(base(), dst_db)
        apply_migrations(src)
        psql(src, load_seed())
        copy_database(src, dst)
        if compare(dump(src), dump(dst)):
            print("self-test: a real dump/restore did not match")
            return 1
        psql(dst, "UPDATE homes SET uid = uid + 1")
        psql(dst, "UPDATE homes SET registered_at = '2026-01-01T00:00:00Z'")
        psql(dst, "UPDATE ledger SET reserved_gpu_standard = reserved_gpu_standard + 1")
        tables = sorted({p["table"] for p in compare(dump(src), dump(dst))})
        ok = tables == ["homes", "ledger"]
        print("self-test:", "detected drift in " + ",".join(tables) if ok else f"FAILED {tables}")
        return 0 if ok else 1
    finally:
        for db in created:
            try:
                psql(admin, f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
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

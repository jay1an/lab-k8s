#!/usr/bin/env python3
"""Inspect a Coder PostgreSQL dump and, optionally, verify a restore.

Default mode is fully offline: it reads the PostgreSQL custom-format header,
computes SHA-256 and reports whether the archive is structurally usable. It
needs no cluster access, no root and no database.

Cluster modes operate on a dump path that already exists *inside* the postgres
pod (for example on the backups PVC). They never stream a file through
``kubectl exec -i``: that client stream is known to hang after the remote
command exits, so the operator places the file first and passes ``--in-pod``.

    # offline structural check (run by the worker)
    python3 db-verify.py --dump backups/coder.dump

    # read-only TOC check inside the pinned postgres pod (joint acceptance)
    python3 db-verify.py --dump backups/coder.dump --pod postgres-0 \
        --namespace lab-platform --in-pod /backups/coder.dump

    # explicit restore comparison; creates and drops a scratch database
    python3 db-verify.py --dump backups/coder.dump --pod postgres-0 \
        --namespace lab-platform --in-pod /backups/coder.dump \
        --reference coder --execute

No password, connection string or row content is printed.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time

REQUIRED = {"users", "workspaces", "workspace_builds", "templates", "template_versions", "files"}
TABLE = re.compile(r"^\d+; \d+ \d+ TABLE public (\S+) ", re.MULTILINE)
COMPRESSION = {0: "none", 1: "gzip", 2: "lz4", 3: "zstd"}


def digest(path):
    sha = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


def inspect(path):
    """Parse the fixed custom-format preamble; no decompression or SQL is executed."""
    with open(path, "rb") as stream:
        header = stream.read(16)
    if len(header) < 11 or header[:5] != b"PGDMP":
        raise SystemExit("not a PostgreSQL custom-format archive (missing PGDMP magic)")
    major, minor = header[5], header[6]
    revision, int_size, off_size, fmt = header[7], header[8], header[9], header[10]
    compression = None
    if (major, minor) >= (1, 15):
        compression = COMPRESSION.get(header[11] if len(header) > 11 else -1, "unknown")
    report = {
        "version": 1, "mode": "offline", "dumpSha256": digest(path),
        "dumpBytes": os.path.getsize(path),
        "dumpVersion": "%d.%d-%d" % (major, minor, revision),
        "intSize": int_size, "offSize": off_size, "format": fmt,
        "compression": compression,
        "customFormat": fmt == 1,
    }
    report["usable"] = report["customFormat"] and int_size == 4 and off_size == 8
    return report


def kubectl(namespace, args):
    done = subprocess.run(["kubectl", "-n", namespace, *args], capture_output=True, timeout=300)
    if done.returncode:
        message = (done.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise SystemExit("kubectl failed: " + " ".join(message[-3:]))
    return done.stdout.decode("utf-8", "replace")


def toc(pod, namespace, path):
    return kubectl(namespace, ["exec", pod, "--", "pg_restore", "--list", path])


def tables(toc_text):
    return sorted(set(TABLE.findall(toc_text)))


def psql(namespace, pod, database, statement, user="coder"):
    return kubectl(namespace, ["exec", pod, "--", "psql", "-U", user, "-d", database, "-tAc", statement]).strip()


def counts(namespace, pod, database, tables, user="coder"):
    return {table: int(psql(namespace, pod, database, "select count(*) from public.%s" % table, user))
            for table in tables}


def compare(namespace, pod, dump, reference, toc_text, user="coder"):
    scratch = "coder_verify_%s" % format(int(time.time() * 1000), "x")
    found = tables(toc_text)
    missing = sorted(REQUIRED - set(found))
    result = {"version": 1, "mode": "execute", "scratchDatabase": scratch, "reference": reference,
              "tablesInDump": len(found), "missingRequiredTables": missing}
    try:
        psql(namespace, pod, "postgres", "CREATE DATABASE %s" % scratch, user)
        kubectl(namespace, ["exec", pod, "--", "pg_restore", "--no-owner", "--no-acl",
                            "--dbname", scratch, dump])
        restored = counts(namespace, pod, scratch, sorted(REQUIRED), user)
        expected = counts(namespace, pod, reference, sorted(REQUIRED), user)
        result.update({"restored": restored, "expected": expected, "countsMatch": restored == expected,
                       "status": "counts_only_not_acceptance",
                       "requiredFingerprintStep": "db-verify.py --fingerprint --dsn-a <source> --dsn-b <restored>"})
    finally:
        psql(namespace, pod, "postgres", "DROP DATABASE IF EXISTS %s" % scratch, user)
    return result


FINGERPRINT_TABLES = {
    "users": ["id", "username", "hashed_password", "status"],
    "workspaces": ["id", "owner_id", "template_id", "name"],
    "templates": ["id", "name"],
    "template_versions": ["id", "template_id", "name"],
    "workspace_builds": ["id", "workspace_id", "template_version_id", "build_number"],
    "files": ["id", "hash", "data"],
}


def psql_query(psql, dsn, statement):
    done = subprocess.run([psql, dsn, "-tAc", statement], capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise SystemExit("psql failed: " + done.stderr.strip().splitlines()[0][:200])
    return done.stdout.strip()


def column_types(psql, dsn, table):
    rows = psql_query(psql, dsn,
        "SELECT column_name || ':' || data_type FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name='%s'" % table)
    return {line.split(":", 1)[0]: line.split(":", 1)[1] for line in rows.splitlines() if ":" in line}


def fingerprint(psql, dsn):
    result = {}
    for table, columns in FINGERPRINT_TABLES.items():
        if psql_query(psql, dsn, "SELECT to_regclass('public.%s') IS NOT NULL" % table) != "t":
            result[table] = {"missing": True}
            continue
        types = column_types(psql, dsn, table)
        missing = [column for column in columns if column not in types]
        if missing:
            result[table] = {"missingColumns": missing}
            continue
        count = int(psql_query(psql, dsn, "SELECT count(*) FROM public.%s" % table))
        digests = {}
        for column in columns:
            expression = ("encode(%s, 'hex')" % column) if types[column] == "bytea" else ("%s::text" % column)
            digests[column] = psql_query(
                psql, dsn,
                "SELECT md5(coalesce(string_agg(coalesce(%s, '<null>'), ',' ORDER BY id::text), '')) "
                "FROM public.%s" % (expression, table))[:16]
        result[table] = {"count": count, "digests": digests}
    return result


def compare_fingerprints(psql, dsn_a, dsn_b):
    a, b = fingerprint(psql, dsn_a), fingerprint(psql, dsn_b)
    problems = []
    for table in sorted(FINGERPRINT_TABLES):
        left, right = a.get(table, {}), b.get(table, {})
        if left.get("missing") or right.get("missing"):
            problems.append(table + ": required table missing")
            continue
        if left.get("missingColumns") or right.get("missingColumns"):
            problems.append(table + ": required column missing")
            continue
        if left.get("count") != right.get("count"):
            problems.append(table + ": row count differs")
        for column in FINGERPRINT_TABLES[table]:
            if left["digests"].get(column) != right["digests"].get(column):
                problems.append("%s.%s: digest differs (id/owner/association/value/hash changed)" % (table, column))
    return {"version": 1, "mode": "fingerprint", "problems": problems,
            "tables": sorted(FINGERPRINT_TABLES), "ok": not problems}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dump", help="dump path readable by this user")
    parser.add_argument("--pod")
    parser.add_argument("--namespace", default="lab-platform")
    parser.add_argument("--in-pod", help="same dump path inside the pod (required for --pod modes)")
    parser.add_argument("--reference", default="coder")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--fingerprint", action="store_true", help="compare immutable IDs/associations between two DSNs")
    parser.add_argument("--psql", default="psql")
    parser.add_argument("--dsn-a")
    parser.add_argument("--dsn-b")
    args = parser.parse_args()

    if args.fingerprint:
        if not args.dsn_a or not args.dsn_b:
            parser.error("--fingerprint requires --dsn-a and --dsn-b")
        report = compare_fingerprints(args.psql, args.dsn_a, args.dsn_b)
        print(json.dumps(report, indent=1, sort_keys=True))
        return 0 if report["ok"] else 1
    if not args.dump:
        parser.error("--dump is required outside fingerprint mode")
    report = inspect(args.dump)
    if args.pod or args.execute:
        if not args.pod or not args.in_pod:
            parser.error("--pod modes require --pod and --in-pod; stdin streaming is intentionally not used")
        toc_text = toc(args.pod, args.namespace, args.in_pod)
        found = tables(toc_text)
        report.update({"mode": "toc", "tables": found,
                       "missingRequiredTables": sorted(REQUIRED - set(found))})
        if args.execute:
            report = compare(args.namespace, args.pod, args.in_pod, args.reference, toc_text)
    print(json.dumps(report, indent=2, sort_keys=True))
    if report.get("status") == "counts_only_not_acceptance":
        return 2  # counts are not a restore acceptance; fingerprint step is mandatory
    return 0 if report.get("usable", report.get("match", False)) else 1


if __name__ == "__main__":
    sys.exit(main())

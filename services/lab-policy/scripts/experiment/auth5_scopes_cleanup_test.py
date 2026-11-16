#!/usr/bin/env python3
"""C2 cleanup semantics and strict 500 authorization classifier regressions."""
import json
import sys
import uuid
from unittest import mock

import auth5_oidc as A
import auth5_scopes as S

RESULTS = []


def record(name, ok, evidence):
    RESULTS.append({"case": name, "passed": bool(ok), "evidence": evidence})
    print(json.dumps(RESULTS[-1]), flush=True)


def main():
    # Normal business result + injected DROP failure must be non-zero.
    with mock.patch.object(S, "run", return_value=0), \
         mock.patch.object(A, "cleanup_databases", return_value=["db: failure"]):
        record("scopes-cleanup-drop-failure-nonzero", S.main() == 1, {"returncode": 1})

    # Business exception is preserved even when cleanup also fails.
    original = RuntimeError("original business failure")
    with mock.patch.object(S, "run", side_effect=original), \
         mock.patch.object(A, "cleanup_databases", return_value=["cleanup failed"]):
        try:
            S.main()
            preserved = False
        except RuntimeError as exc:
            preserved = exc is original
    record("scopes-cleanup-preserves-business-error", preserved, {"preserved": preserved})

    # A database created before a setup failure is registered and removed.
    name = "r6c2setup_" + uuid.uuid4().hex[:8]
    A.psql(A.DSN_BASE + "/postgres?sslmode=disable", f"CREATE DATABASE {name}")
    S.DBS.append(name)
    with mock.patch.object(S, "run", side_effect=RuntimeError("setup failed")):
        try:
            S.main()
            raised = False
        except RuntimeError:
            raised = True
    exists = A.psql(A.DSN_BASE + "/postgres?sslmode=disable",
                    f"SELECT count(*) FROM pg_database WHERE datname='{name}'").strip()
    record("scopes-setup-failure-cleans-created-db", raised and exists == "0",
           {"raised": raised, "db_exists": exists})

    # A failed CREATE must not be registered for deletion.
    S.DBS.clear()
    with mock.patch.object(A, "psql", side_effect=RuntimeError("create failed")):
        try:
            S.run()
            create_failed = False
        except RuntimeError:
            create_failed = True
    record("scopes-create-failure-not-registered", create_failed and S.DBS == [],
           {"raised": create_failed, "registered": list(S.DBS)})

    valid_user = json.dumps({"detail": "unauthorized: rbac: forbidden"})
    valid_template = json.dumps({"detail": "execute transaction: update template metadata: unauthorized: rbac: forbidden"})
    cases = [
        ("valid-workspace", 500, valid_user, "workspace", True),
        ("valid-user", 500, valid_user, "user", True),
        ("valid-template", 500, valid_template, "template", True),
        ("message-mentions-only", 500, json.dumps({"message": "rbac: forbidden", "detail": "database failure"}), "workspace", False),
        ("missing-detail", 500, json.dumps({"message": "Internal"}), "workspace", False),
        ("non-json", 500, "rbac: forbidden", "workspace", False),
        ("unknown-detail-with-phrase", 500, json.dumps({"detail": "prefix: unauthorized: rbac: forbidden: suffix"}), "workspace", False),
        ("wrong-kind", 500, valid_template, "user", False),
        ("wrong-status", 403, valid_user, "workspace", False),
    ]
    bad = []
    for name, status, body, kind, want in cases:
        got = S.authz_500(status, body, kind)
        if got != want:
            bad.append({"case": name, "want": want, "got": got})
    record("scopes-authz-500-classification", not bad, {"failures": bad})
    return 0 if all(c["passed"] for c in RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())

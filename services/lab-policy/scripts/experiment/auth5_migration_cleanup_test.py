#!/usr/bin/env python3
"""C1 cleanup semantics: DROP failure makes main non-zero; original errors survive."""
import sys
from unittest import mock

import auth5_migration as M

RESULTS = []


def record(name, ok, evidence):
    RESULTS.append({"case": name, "passed": bool(ok), "evidence": evidence})
    print(__import__("json").dumps(RESULTS[-1]), flush=True)


def main():
    with mock.patch.object(M, "run", return_value=0), \
         mock.patch.object(M.A, "cleanup_databases", return_value=["db: failure"]):
        record("migration-cleanup-failure-nonzero", M.main() == 1, {"returncode": 1})

    original = RuntimeError("original migration failure")
    calls = []
    with mock.patch.object(M, "run", side_effect=original), \
         mock.patch.object(M.A, "cleanup_databases", side_effect=lambda names: calls.append(list(names)) or []):
        try:
            M.main()
            survived = False
        except RuntimeError as exc:
            survived = exc is original
    record("migration-cleanup-preserves-original-error", survived and len(calls) == 1,
           {"preserved": survived, "cleanup_calls": len(calls)})
    return 0 if all(c["passed"] for c in RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())

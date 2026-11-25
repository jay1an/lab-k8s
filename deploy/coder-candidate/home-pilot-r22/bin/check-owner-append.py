#!/usr/bin/env python3
"""Validate an exact owner-list append; emits only the resulting flag value."""
import argparse, re, sys

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--current", required=True, help="comma-separated current --pilot-owners")
    ap.add_argument("--append", required=True, help="comma-separated new owner UUIDs")
    a = ap.parse_args()
    current = [x for x in a.current.split(",") if x]
    add = [x for x in a.append.split(",") if x]
    if not current or any(not UUID.match(x) for x in current + add):
        print("REFUSED: owner list must contain concrete UUIDs only", file=sys.stderr)
        return 2
    if len(set(current)) != len(current) or len(set(add)) != len(add):
        print("REFUSED: duplicate owner UUID", file=sys.stderr)
        return 2
    if set(current) & set(add):
        print("REFUSED: appended owner already present", file=sys.stderr)
        return 2
    if "*" in current + add or len(add) > 2:
        print("REFUSED: no wildcard and at most two pilot additions", file=sys.stderr)
        return 2
    print(",".join(current + add))
    return 0

if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Offline stub for the W2 migration gate; replace with the actual CLI later."""
import json, sys
FIELDS = ("owner_id", "workspace_id", "state", "home_claim", "writes_blocked", "epoch")

def parse(raw):
    data = json.loads(raw)
    missing = [k for k in FIELDS if k not in data]
    if missing: raise ValueError("missing fields: " + ",".join(missing))
    if data["state"] not in ("READY", "BLOCKED", "MIGRATING", "VERIFIED"):
        raise ValueError("unknown migration state")
    return {k: data[k] for k in FIELDS}

def main():
    try:
        print(json.dumps(parse(sys.stdin.read())))
        return 0
    except Exception as exc:
        print("REFUSED: " + str(exc), file=sys.stderr); return 2
if __name__ == "__main__": sys.exit(main())

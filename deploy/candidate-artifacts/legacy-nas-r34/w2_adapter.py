#!/usr/bin/env python3
"""Normalize the actual W2 home-migrate status JSON for the R34 operator."""
import argparse, json, re, sys
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
STATES = {"COPYING", "SWITCHED", "CANCELLED"}

def normalize(raw, expected_owner=None):
    if not isinstance(raw, dict): raise ValueError("status must be an object")
    if "migration" in raw and raw["migration"] is None and "owner_id" in raw:
        owner = str(raw["owner_id"])
        if expected_owner and owner != expected_owner: raise ValueError("owner does not match the requested owner")
        return {"owner_id": owner, "workspace_id": raw.get("workspace_id"), "state": "NONE",
                "home_claim": None, "writes_blocked": False, "epoch": raw.get("revision")}
    state = raw.get("state")
    if state not in STATES: raise ValueError("unknown W2 migration state: " + str(state))
    owner = str(raw.get("owner_id", ""))
    if not UUID.match(owner): raise ValueError("missing/invalid owner_id")
    if expected_owner and owner != expected_owner: raise ValueError("owner does not match the requested owner")
    target = raw.get("target") or {}
    old = raw.get("old_home") or {}
    claim = target.get("claim") or old.get("claim")
    if state in ("COPYING", "SWITCHED") and not claim: raise ValueError("missing target/old home claim")
    if claim and claim != "home-" + owner.replace("-", ""):
        raise ValueError("migration claim is not the canonical owner claim")
    # W2 has no workspace_id/epoch; owner-scoped status is the trusted object.
    # Keep optional fields only when W2 adds them, never invent them.
    return {"owner_id": owner, "workspace_id": raw.get("workspace_id"),
            "state": state, "home_claim": claim,
            "writes_blocked": state == "COPYING",
            "epoch": raw.get("revision", raw.get("updated_at"))}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--owner", help="expected owner UUID")
    ap.add_argument("--input", help="JSON file; default stdin")
    a = ap.parse_args()
    try:
        raw = json.load(open(a.input)) if a.input else json.load(sys.stdin)
        out = normalize(raw, a.owner)
    except Exception as exc:
        print("REFUSED: " + str(exc), file=sys.stderr); return 2
    print(json.dumps(out, sort_keys=True)); return 0
if __name__ == "__main__": sys.exit(main())

#!/usr/bin/env python3
"""Read-only conflict check.
nextcloud: `php occ user:list --info --limit=0 --output=json` (uid -> object)
keycloak:  full paginated admin users array
Exit 0 clean, 1 conflicts, 2 malformed/insufficient input. Output is redacted.
"""
import hashlib, json, sys

def fail(msg):
    print(json.dumps({"error": msg}, sort_keys=True)); raise SystemExit(2)

def token(v):
    return hashlib.sha256(v.encode()).hexdigest()[:12]

def field(row, key, where):
    v = row.get(key)
    if not isinstance(v, str) or not v.strip(): fail(f"{where} has missing/non-string/blank {key}")
    return v.strip().lower()

if len(sys.argv) != 3: fail("usage: conflict-check.py nextcloud-users.json keycloak-users.json")
try:
    nc = json.load(open(sys.argv[1])); kc = json.load(open(sys.argv[2]))
except Exception as e: fail("invalid JSON: " + type(e).__name__)
if not isinstance(nc, dict) or not isinstance(kc, list): fail("expected Nextcloud object and Keycloak array")
by_name, by_email = {}, {}
for uid, row in nc.items():
    if not isinstance(row, dict): fail(f"Nextcloud entry {token(str(uid))} is not an info object; use --info")
    ref = token(str(uid)); name = field(row, "user_id", f"Nextcloud entry {ref}")
    email = field(row, "email", f"Nextcloud entry {ref}")
    by_name[name] = row; by_email[email] = row
bad = []
for i, u in enumerate(kc):
    if not isinstance(u, dict): fail(f"Keycloak entry {i} is not an object")
    name = field(u, "username", f"Keycloak entry {i}")
    email = field(u, "email", f"Keycloak entry {i}")
    hit = by_name.get(name) or by_email.get(email)
    if hit:
        # backend contains oidc + same email is NOT proof of the same provider/sub.
        kind = "needs_identity_check" if "oidc" in str(hit.get("backend", "")).lower() else "local_conflict"
        bad.append({"kind": kind, "keycloak_ref": token(name + "|" + email),
                    "nextcloud_ref": token(str(hit.get("user_id", "")) + "|" + str(hit.get("email", "")))})
print(json.dumps({"conflicts": bad, "count": len(bad)}, indent=2, sort_keys=True))
raise SystemExit(1 if bad else 0)

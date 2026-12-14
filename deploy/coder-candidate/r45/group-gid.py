#!/usr/bin/env python3
"""Derive actual Nextcloud user_oidc GIDs for full group paths.
GID = sha256('<providerId>_0_<path>') for unique-uid=1 (upstream LocalIdService)."""
import hashlib, json, sys
if len(sys.argv) < 3:
    raise SystemExit("usage: group-gid.py PROVIDER_ID /lab-students /lab-teachers ...")
pid = sys.argv[1]
if not pid.isdigit(): raise SystemExit("provider ID must be numeric from occ user_oidc:provider nextcloud --output=json")
print(json.dumps({p: hashlib.sha256((pid + "_0_" + p).encode()).hexdigest() for p in sys.argv[2:]}, indent=2, sort_keys=True))

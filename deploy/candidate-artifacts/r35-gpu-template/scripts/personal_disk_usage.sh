#!/bin/sh
# Coder agent metadata script: one-line JSON, fixed trusted Home mount.
# owner/workspace/volume are injected from official datasources + the gate;
# this script never accepts a user path and never scans file contents.
set -eu
exec python3 - <<'PY'
import json
import os

owner_id = "${owner_id}"
workspace_id = "${workspace_id}"
volume_name = "${volume_name}"
home_path = "${home_path}"
if not owner_id or not workspace_id or not volume_name:
    raise SystemExit("trusted identity/volume is incomplete")
st = os.statvfs(home_path)
frsize = st.f_frsize or st.f_bsize
total = st.f_blocks * frsize
used = (st.f_blocks - st.f_bfree) * frsize
available = st.f_bavail * frsize
print(json.dumps({
    "schema_version": 1,
    "owner_id": owner_id,
    "workspace_id": workspace_id,
    "volume_name": volume_name,
    "total_bytes": total,
    "used_bytes": used,
    "available_bytes": available,
}, separators=(",", ":")))
PY

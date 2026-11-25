#!/usr/bin/env python3
"""Validate real R22 pilot inputs; never invents UUID/UID/GID/username."""
import json, sys
from pathlib import Path

def fail(msg): print("REFUSED: " + msg); raise SystemExit(2)

p = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("r22-pilot-input.json")
try: d = json.loads(p.read_text())
except Exception as e: fail(f"cannot read {p}: {e}")
if d.get("status") != "READY-FOR-EXECUTION": fail("status must be READY-FOR-EXECUTION after real UUIDs are filled")
admin = (d.get("admin") or {}).get("coder_user_id")
if not admin or str(admin).startswith("0000"): fail("real admin coder_user_id missing")
seen_ids, seen_uids, seen_projects, seen_names = set(), set(), set(), set()
for name in ("A", "B"):
    m = (d.get("members") or {}).get(name)
    if not m: fail(f"member {name} missing")
    for k in ("coder_user_id", "username", "linux_username", "uid", "gid"):
        if not m.get(k): fail(f"member {name}.{k} missing")
    if m.get("is_admin") is not False: fail(f"member {name} must not be admin")
    if m["coder_user_id"] in seen_ids: fail("member UUIDs must differ")
    if m["uid"] in seen_uids or m["gid"] in seen_uids: fail("member UIDs/GIDs must be distinct")
    if m["linux_username"] in seen_names: fail("short usernames must be distinct")
    seen_ids.add(m["coder_user_id"]); seen_uids |= {m["uid"], m["gid"]}; seen_names.add(m["linux_username"])
    b = m.get("budget") or {}
    if b.get("gpu_standard") != 0 or b.get("gpu_premium") != 0 or b.get("scratch_bytes") != 0:
        fail(f"member {name}: GPU/scratch must be 0")
want = {"A": (2000, 4 << 30, 2, 1 << 30), "B": (1000, 2 << 30, 1, 2 << 30)}
for name, (cpu, mem, ws, home) in want.items():
    m = d["members"][name]; b = m["budget"]; spec = m.get("workspace_spec") or {}
    if b.get("cpu_millicores") != cpu or b.get("memory_bytes") != mem or b.get("max_workspaces") != ws or b.get("home_bytes") != home:
        fail(f"member {name}: pilot budget must be {cpu}m/{mem} bytes/{ws}ws/{home} bytes")
    if spec.get("cpu_millicores") != 1000 or spec.get("memory_bytes") != 2 << 30:
        fail(f"member {name}: per-workspace spec must be 1000m/2GiB")
    if spec.get("gpu_standard") != 0 or spec.get("gpu_premium") != 0 or spec.get("scratch_bytes") != 0:
        fail(f"member {name}: per-workspace GPU/scratch must be 0")
    if name == "A" and cpu * ws < spec["cpu_millicores"] * ws and cpu != 2000:
        fail("member A total CPU must cover two workspaces")
    if (m.get("home") or {}).get("requested_bytes") != home: fail(f"member {name}: home target mismatch")
print(json.dumps({"ok": True, "members": {k: {"coder_user_id": d["members"][k]["coder_user_id"],
  "uid": d["members"][k]["uid"], "gid": d["members"][k]["gid"], "home_bytes": d["members"][k]["budget"]["home_bytes"]}
  for k in ("A", "B")}, "backup_target": d.get("backup_target")}, indent=2))

#!/usr/bin/env python3
"""Read-only R22 pilot input preflight. Never contacts a cluster, DB, or IdP."""
import argparse, json, re, sys

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
SHORT = re.compile(r"^[a-z_][a-z0-9_-]{0,30}$")
BAD = re.compile(r"(example|sample|template|synthetic|change-?me|0000)", re.I)

def fail(msg):
    print(json.dumps({"decision": "REFUSED", "reason": msg}, ensure_ascii=False))
    return 2

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--current-owners", default="", help="comma-separated current Runtime owner UUIDs")
    args = ap.parse_args()
    try:
        raw = open(args.input, encoding="utf-8").read()
        doc = json.loads(raw)
    except Exception as exc:
        return fail(f"cannot read input: {exc}")
    if doc.get("status") != "READY-FOR-EXECUTION":
        return fail("status must be READY-FOR-EXECUTION")
    admin = doc.get("admin", {}).get("coder_user_id")
    if admin is None or not UUID.match(admin):
        return fail("real admin Coder UUID is required")
    owner_ids, all_ids, uids, gids, names = [], set(), set(), set(), set()
    for key in ("A", "B"):
        m = doc.get("members", {}).get(key)
        if not isinstance(m, dict):
            return fail(f"member {key} is missing")
        for field in ("coder_user_id", "username", "linux_username", "uid", "gid"):
            if m.get(field) is None or m.get(field) == "":
                return fail(f"member {key}.{field} is required")
        if not UUID.match(m["coder_user_id"]):
            return fail(f"member {key}.coder_user_id is not a real UUID")
        if m.get("is_admin"):
            return fail(f"member {key} must not be admin")
        if not SHORT.match(m["linux_username"]):
            return fail(f"member {key}.linux_username is not a short POSIX name")
        if any(BAD.search(str(m[f])) for f in ("username", "linux_username")):
            return fail(f"member {key} uses a template/synthetic identity")
        if m["coder_user_id"] in all_ids:
            return fail("member UUIDs must be distinct")
        if m["uid"] in uids or m["gid"] in gids:
            return fail("member UID/GID must be distinct")
        if m["linux_username"] in names:
            return fail("member short names must be distinct")
        all_ids.add(m["coder_user_id"]); uids.add(m["uid"]); gids.add(m["gid"]); names.add(m["linux_username"])
        b = m.get("budget", {})
        want = ({"cpu_millicores": 2000, "max_workspaces": 2, "home_bytes": 1073741824}
                if key == "A" else {"cpu_millicores": 1000, "max_workspaces": 1, "home_bytes": 2147483648})
        for f, v in want.items():
            if b.get(f) != v:
                return fail(f"member {key}.budget.{f} must be {v}")
        want_mem = 4294967296 if key == "A" else 2147483648
        if b.get("memory_bytes") != want_mem or b.get("gpu_standard") != 0 or b.get("gpu_premium") != 0 or b.get("scratch_bytes") != 0:
            return fail(f"member {key} budget memory must be {want_mem} bytes, GPU0, scratch0")
        ws = m.get("workspace_spec", {})
        if ws.get("cpu_millicores") != 1000 or ws.get("memory_bytes") != 2147483648 or ws.get("gpu_standard") != 0 or ws.get("gpu_premium") != 0 or ws.get("scratch_bytes") != 0:
            return fail(f"member {key}.workspace_spec must be 1000m/2GiB, GPU0, scratch0")
        h = m.get("home", {})
        if h.get("backend_kind") != "longhorn" or h.get("requested_bytes") != want["home_bytes"]:
            return fail(f"member {key} Home must be Longhorn with requested_bytes={want['home_bytes']}")
    bt = doc.get("backup_target", {})
    if bt.get("longhorn_target_name") != "nas-main":
        return fail("backup target name must be nas-main")
    if bt.get("volume_field") != "Volume.spec.backupTargetName" or bt.get("switch_now") is not False:
        return fail("target must be verified on Volume.spec.backupTargetName and not switch the default now")
    if not str(bt.get("expected_url", "")).startswith("nfs://192.168.1.201:/nas/longhorn-backup"):
        return fail("expected_url must be the W1 nas-main URL")
    if admin in all_ids:
        return fail("admin must be a distinct identity, not member A/B")
    current = [x for x in args.current_owners.split(",") if x]
    for old in current:
        if not UUID.match(old):
            return fail(f"current owner is not a UUID: {old}")
    if any(x in current for x in all_ids):
        return fail("new member UUIDs must not already be current owners")
    print(json.dumps({"decision": "READY", "members": sorted(all_ids),
                      "target": "nas-main", "note": "read-only preflight; no request sent"}, indent=2))
    return 0

if __name__ == "__main__":
    sys.exit(main())

#!/bin/sh
# Remove only stale memberships in the managed group scope. Never touches project,
# library, site-admin or unrelated local groups.
# Usage: NC=/path/to/nextcloud UID_TO_FIX=<uid> \
#        MANAGED_GIDS="gid1,gid2" KEEP_GIDS="gid2" remove-stale-groups.sh
set -eu
: "${NC:?NC required}" "${UID_TO_FIX:?UID_TO_FIX required}"
: "${MANAGED_GIDS:?MANAGED_GIDS required}" "${KEEP_GIDS?KEEP_GIDS required}"
[ "$UID_TO_FIX" = "admin" ] && { echo "refusing emergency admin account" >&2; exit 2; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
PHP=${PHP:-php}
occ() { "$PHP" "$NC/occ" "$@"; }
occ user:info "$UID_TO_FIX" --output=json > "$tmp/before.json"
python3 - "$tmp/before.json" "$MANAGED_GIDS" "$KEEP_GIDS" > "$tmp/plan.json" <<'PY'
import json, sys
path, managed, keep = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    groups = json.load(open(path)).get("groups")
except Exception:
    raise SystemExit("invalid user:info JSON")
if not isinstance(groups, list) or any(not isinstance(g, str) or not g for g in groups):
    raise SystemExit("invalid groups list")
m = [g.strip() for g in managed.split(",") if g.strip()]
k = [g.strip() for g in keep.split(",") if g.strip()] if keep.strip() else []
if not m: raise SystemExit("MANAGED_GIDS must not be empty")
if any(g not in m for g in k): raise SystemExit("KEEP_GIDS must be a subset of MANAGED_GIDS")
remove = [g for g in groups if g in m and g not in k]
print(json.dumps({"before": groups, "managed": m, "keep": k, "remove": remove}))
PY
cat "$tmp/plan.json"
python3 - "$tmp/plan.json" > "$tmp/remove.txt" <<'PY'
import json, sys
for g in json.load(open(sys.argv[1]))["remove"]: print(g)
PY
while IFS= read -r gid; do
  [ -z "$gid" ] && continue
  occ group:removeuser "$gid" "$UID_TO_FIX"
done < "$tmp/remove.txt"
occ user:info "$UID_TO_FIX" --output=json > "$tmp/after.json"
python3 - "$tmp/after.json" "$tmp/plan.json" <<'PY'
import json, sys
after = json.load(open(sys.argv[1])).get("groups")
plan = json.load(open(sys.argv[2]))
if not isinstance(after, list):
    raise SystemExit("invalid post-removal groups")
if any(g in plan["managed"] and g not in plan["keep"] for g in after):
    raise SystemExit("managed stale group still present")
print(json.dumps({"after": after}))
PY

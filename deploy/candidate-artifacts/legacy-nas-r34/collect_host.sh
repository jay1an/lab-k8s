#!/bin/sh
# R34 protected-host read-only inventory. Default prints the exact command; it
# does not read file contents, credentials or private keys.
set -eu
if [ "${1:-}" != "--execute" ]; then
  printf '%s\n' 'sudo sh /home/jay1an/coder/worktrees/w3-round6-joint/deploy/candidate-artifacts/legacy-nas-r34/collect_host.sh --execute'
  exit 0
fi
if [ "$(id -u)" -ne 0 ] && [ "${R34_ALLOW_NONROOT:-0}" != "1" ]; then
  echo "collect_host: run this --execute step from the operator root terminal" >&2
  exit 2
fi
exec python3 - "${R34_SOURCE_ROOT:-/data/lab-storage-platform/users/913005ccde2e4ecca9878dd770bcaf98/home}" <<'PY'
import json, os, pathlib, stat, sys
root = pathlib.Path(sys.argv[1])
out = {"source": str(root), "exists": root.exists(), "is_dir": root.is_dir()}
if root.exists() and root.is_dir():
    counts = {"files": 0, "dirs": 0, "symlinks": 0, "hidden": 0, "other": 0}
    owners, modes, size = set(), set(), 0
    for current, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            p = pathlib.Path(current) / name
            try: st = p.lstat()
            except OSError: continue
            if name.startswith("."): counts["hidden"] += 1
            if stat.S_ISLNK(st.st_mode): counts["symlinks"] += 1
            elif stat.S_ISREG(st.st_mode): counts["files"] += 1; size += st.st_size
            elif stat.S_ISDIR(st.st_mode): counts["dirs"] += 1
            else: counts["other"] += 1
            owners.add("%d:%d" % (st.st_uid, st.st_gid))
            modes.add(oct(stat.S_IMODE(st.st_mode)))
    out.update({"counts": counts, "owners": sorted(owners), "modes": sorted(modes), "bytes": size})
protected = ["/etc/exports.d", "/etc/lab-storage/executor.json",
             "/data/lab-longhorn-backup", "/etc/systemd/system/lab-nas-legacy-address.service",
             "/etc/systemd/system/lab-nas-legacy-route.service"]
facts = {}
for name in protected:
    p = pathlib.Path(name)
    try:
        st = p.lstat(); facts[name] = {"exists": True, "uid": st.st_uid, "gid": st.st_gid,
                                       "mode": oct(stat.S_IMODE(st.st_mode)),
                                       "type": "dir" if p.is_dir() else "file"}
    except OSError:
        facts[name] = {"exists": False}
out["protected"] = facts
print(json.dumps(out, sort_keys=True))
PY

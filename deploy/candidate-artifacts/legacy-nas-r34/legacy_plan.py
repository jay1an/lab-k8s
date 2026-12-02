#!/usr/bin/env python3
"""Read-only R34 legacy NAS inventory/plan; never contacts a cluster."""
import argparse, json, pathlib, sys
ADMIN = "913005ccde2e4ecca9878dd770bcaf98"
MEMBER = "ef9e04e75ecd42488d0f00eaf4a11286"
ADMIN_PV = "lab-home-913005ccde2e4ecca9878dd770bcaf98"
MEMBER_PV = "lab-home-ef9e04e75ecd42488d0f00eaf4a11286"
LEGACY = {
 "lab-coder-pilot-ws-datasets", "lab-coder-pilot-ws-home", "lab-coder-pilot-ws-models",
 "lab-coder-rollout-member-home", "lab-datasets-585608cacffb4ccda426cec3c4d5dd6e",
 "lab-home-585608cacffb4ccda426cec3c4d5dd6e", "lab-models-585608cacffb4ccda426cec3c4d5dd6e",
}
PROTECTED = {"lab-home-0a985f29705f46bbbf6dcaf0e8915d62", "lab-home-ad3c649967434726b209836922715c87"}

def load(path):
    data = json.loads(pathlib.Path(path).read_text())
    if not isinstance(data.get("legacy_storage"), list):
        raise ValueError("storage audit lacks legacy_storage")
    return data

def plan(data):
    by_name = {}
    other = []
    for pv in data["legacy_storage"]:
        name = pv.get("name")
        if not name or name in by_name:
            raise ValueError("duplicate/empty PV name")
        by_name[name] = pv
        if (pv.get("csi") or {}).get("driver") != "nfs.csi.k8s.io":
            other.append(name)
    admin = by_name.get(ADMIN_PV)
    member = by_name.get(MEMBER_PV)
    if admin is None or member is None:
        raise ValueError("required admin/member Home PV missing")
    nfs_names = {name for name, pv in by_name.items() if (pv.get("csi") or {}).get("driver") == "nfs.csi.k8s.io"}
    unknown = nfs_names - LEGACY - {ADMIN_PV, MEMBER_PV} - PROTECTED
    if PROTECTED & LEGACY:
        raise ValueError("a protected r22 Home is in the retire whitelist")
    if unknown:
        raise ValueError("unexpected PVs require review: " + ",".join(sorted(unknown)))
    return {
        "decision": "PLAN",
        "admin": {"pv": ADMIN_PV, "uid": ADMIN, "uid_gid": "10000:10000", "preserve": True,
                  "target": "Longhorn RWX home-913005ccde2e4ecca9878dd770bcaf98",
                  "source_retention": "retain until copy/readback and login verification"},
        "member": {"pv": MEMBER_PV, "uid": MEMBER, "retire_only_after": ["Coder account/IdP check", "workspace stop/delete", "ledger release"]},
        "legacy_pvs": sorted(LEGACY & set(by_name)),
        "protected": sorted(PROTECTED & nfs_names),
        "other_non_nfs_pvs": sorted(other),
        "steps": [
            "W2 gate/status: block new writes during copy; keep admin login/role",
            "root: copy source Home with archive/hidden/xattrs/ACL; retain source",
            "root: verify hidden files, symlinks, modes, UID/GID and short-name write",
            "create Retain pre-bound Longhorn RWX target; attach only after verification",
            "stop/delete member workspace via Coder/Policy; verify ledger release; then account/old claim",
            "retire only the seven named legacy PV/PVCs after controller/consumer check",
            "migrate default backup target to an isolated NAS subdirectory and verify restore",
            "last: stop legacy address/route services and remove exact old policy/export entries",
        ],
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    try:
        result = plan(load(a.audit))
    except Exception as exc:
        print("REFUSED: " + str(exc), file=sys.stderr); return 2
    text = json.dumps(result, indent=2) + "\n"
    if a.out:
        pathlib.Path(a.out).write_text(text)
    print(text, end="")
    return 0
if __name__ == "__main__": sys.exit(main())

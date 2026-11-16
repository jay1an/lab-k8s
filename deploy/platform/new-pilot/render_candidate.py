#!/usr/bin/env python3
"""Render reviewable pilot inputs from one explicit JSON spec.

Never guesses POSIX identities: when uid/project_id are null the plan is still
rendered (PVC/PV names, DB DDL, conflict report) but the storage config is
marked NOT executable and execution is refused.
"""
import argparse, hashlib, json, re, sys, uuid
from pathlib import Path


def err(msg): raise SystemExit("invalid input: " + msg)


def load(path):
    data = json.loads(Path(path).read_text())
    if data.get("version") != 1: err("version must be 1")
    for key in ("environment", "namespace", "storage", "reserved", "users", "databases"):
        if key not in data: err("missing " + key)
    if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", data["namespace"]): err("invalid namespace")
    if len(data["users"]) != 2: err("pilot expects exactly two users")
    seen_uuid, seen_uid, seen_proj = set(), set(), set()
    for user in data["users"]:
        uid = uuid.UUID(user["coder_user_id"])
        if str(uid) != user["coder_user_id"] or uid.int == 0: err("non-canonical coder UUID")
        if uid.hex in seen_uuid: err("duplicate coder UUID")
        seen_uuid.add(uid.hex)
        if user["uid"] is not None:
            if not isinstance(user["uid"], int) or not 10000 <= user["uid"] <= 2147483647 or user["uid"] in seen_uid:
                err("invalid or duplicate uid")
            seen_uid.add(user["uid"])
        if user["project_id"] is not None:
            if not isinstance(user["project_id"], int) or not 100000 <= user["project_id"] <= 2147483647 or user["project_id"] in seen_proj:
                err("invalid or duplicate project_id")
            seen_proj.add(user["project_id"])
        if (user["uid"] is None) != (user["project_id"] is None):
            err("uid and project_id must be provided together")
        if not isinstance(user["quota_mib"], int) or user["quota_mib"] <= 0: err("bad quota")
        if not isinstance(user["inode_limit"], int) or user["inode_limit"] < 128: err("bad inode limit")
    storage = data["storage"]
    for key in ("mountpoint", "root", "filesystem_uuid", "nfs_server", "allowed_networks"):
        if key not in storage: err("storage." + key)
    root = storage["root"]
    if not root.startswith(storage["mountpoint"].rstrip("/") + "/"): err("root must be below mountpoint")
    for reserved in data["reserved"]["paths"]:
        if root == reserved or root.startswith(reserved + "/") or reserved.startswith(root + "/"):
            err("storage root conflicts with reserved path " + reserved)
    return data


def storage_config(data, users):
    storage = data["storage"]
    return {"version": 1, "purpose": "production", "mountpoint": storage["mountpoint"],
            "filesystem_uuid": storage["filesystem_uuid"], "storage_root": storage["root"],
            "nfs_server": storage["nfs_server"], "allowed_networks": storage["allowed_networks"],
            "public_capacity_mib": 51200, "users": users}


def render(data):
    executable = all(user["uid"] is not None for user in data["users"])
    if executable:
        try:
            if str(uuid.UUID(data["storage"]["filesystem_uuid"])) != data["storage"]["filesystem_uuid"]:
                err("filesystem_uuid must be canonical before an executable render")
        except ValueError:
            err("filesystem_uuid must be read from findmnt before an executable render")
    users, homes = [], []
    for user in data["users"]:
        key = uuid.UUID(user["coder_user_id"]).hex
        namespace = "coder-u-" + user["coder_user_id"]
        homes.append({"coder_user_id": user["coder_user_id"], "namespace": namespace,
                      "claim": "home-" + key, "volume": "lab-home-" + key,
                      "capacity": "%dMi" % user["quota_mib"], "reclaim": "Retain",
                      "mount": "/home/" + user["username"], "uid": user["uid"], "project_id": user["project_id"],
                      "state": "READY_TO_APPLY" if executable else "PLAN_ONLY_AWAITING_REGISTRY"})
        if executable:
            users.append({"id": user["coder_user_id"], "uid": user["uid"],
                          "project_id": user["project_id"], "quota_mib": user["quota_mib"],
                          "inode_limit": user["inode_limit"]})
    db = data["databases"]
    sql = ["-- candidate only; roles/dbs are new and never replace live data"]
    for name, database in db.items():
        role = database + "_role"
        sql += ["CREATE ROLE %s LOGIN PASSWORD :'%s_password';" % (role, name),
                "CREATE DATABASE %s OWNER %s;" % (database, role)]
    pv_names = [home["volume"] for home in homes]
    reserved_pv = set(data["reserved"].get("pv_names", []))
    for name in pv_names:
        if name in reserved_pv:
            err("PV name " + name + " collides with an existing PV")
    document = {
        "version": 1, "environment": data["environment"], "namespace": data["namespace"],
        "executable": executable,
        "blockedReason": None if executable else "uid/project_id must be read back from the existing registry under root",
        "homes": homes,
        "storageConfig": storage_config(data, users) if executable else None,
        "storagePlan": storage_config(data, [{"id": u["coder_user_id"], "uid": u["uid"] or 0,
                                              "project_id": u["project_id"] or 0,
                                              "quota_mib": u["quota_mib"], "inode_limit": u["inode_limit"]}
                                             for u in data["users"]]) if not executable else None,
        "databases": {"instances": "one new PG18.6 StatefulSet in " + data["namespace"],
                      "sql": "\n".join(sql),
                      "names": db,
                      "retain": {"dataPV": "candidate-pg-data", "backupPV": "candidate-pg-backups", "policy": "Retain"}},
        "conflicts": {"checkedPaths": data["reserved"]["paths"], "checkedPV": pv_names,
                      "existingPV": sorted(reserved_pv), "result": "clear"},
    }
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    data = load(args.inputs)
    document = render(data)
    body = json.dumps(document, indent=1, sort_keys=True) + "\n"
    output = Path(args.output)
    if output.exists(): raise SystemExit("output exists; refusing to overwrite")
    output.write_text(body)
    print(json.dumps({"executable": document["executable"], "blockedReason": document["blockedReason"],
                      "homes": len(document["homes"]), "output": str(output),
                      "sha256": hashlib.sha256(body.encode()).hexdigest()}))
    return 0 if document["executable"] else 3


if __name__ == "__main__":
    sys.exit(main())

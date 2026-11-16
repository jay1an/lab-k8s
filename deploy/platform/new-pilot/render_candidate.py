#!/usr/bin/env python3
"""Render reviewable pilot inputs from one explicit JSON spec.

Never guesses POSIX identities: when uid/project_id are null the plan is still
rendered (PVC/PV names, DB DDL, conflict report) but the storage config is
marked NOT executable and execution is refused.
"""
import argparse, hashlib, json, re, sys, uuid
from pathlib import Path


def err(msg): raise SystemExit("invalid input: " + msg)


def canonical_path(value, label):
    if not isinstance(value, str) or not value.startswith("/") or value.endswith("/") or "//" in value:
        err(label + " must be a canonical absolute path")
    if "/../" in value + "/" or "/./" in value + "/" or value == "/":
        err(label + " contains traversal")
    return value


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
    root = canonical_path(storage["root"], "storage.root")
    canonical_path(storage["mountpoint"], "storage.mountpoint")
    if not root.startswith(storage["mountpoint"] + "/"): err("root must be below mountpoint")
    dbs = data["databases"]
    if not isinstance(dbs, dict) or set(dbs) != {"coder", "policy", "idp"}:
        err("databases must contain coder/policy/idp")
    for name, database in dbs.items():
        if not isinstance(database, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", database):
            err("database names must be lowercase identifiers")
    db_store = data["databaseStorage"]
    for key in ("dataPV", "backupPV", "dataPath", "backupPath", "capacity"):
        if key not in db_store: err("databaseStorage." + key)
    canonical_path(db_store["dataPath"], "databaseStorage.dataPath")
    canonical_path(db_store["backupPath"], "databaseStorage.backupPath")
    if not re.fullmatch(r"[a-z0-9-]{1,63}", db_store["dataPV"]) or not re.fullmatch(r"[a-z0-9-]{1,63}", db_store["backupPV"]):
        err("database PV names must be DNS names")
    reserved = data["reserved"]
    for label, value in (("databaseStorage.dataPath", db_store["dataPath"]), ("databaseStorage.backupPath", db_store["backupPath"])):
        for other in reserved["paths"]:
            if value == other or value.startswith(other + "/") or other.startswith(value + "/"):
                err(label + " conflicts with reserved path " + other)
    for pv in (db_store["dataPV"], db_store["backupPV"]):
        if pv in reserved.get("pv_names", []):
            err("database PV " + pv + " conflicts with an existing PV")
    if set((db_store["dataPV"], db_store["backupPV"])) & {"candidate-pg-data", "candidate-pg-backups"}:
        pass
    if db_store["dataPV"] == db_store["backupPV"]: err("database PVs must differ")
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
    executable = all(user["uid"] is not None and user.get("registry_status") == "READ" for user in data["users"])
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
        "databaseStorage": data["databaseStorage"],
        "postgresManifest": "deploy/platform/new-pilot/postgres-candidate.yaml",
        "databases": {"instances": "one new PG18.6 StatefulSet in " + data["namespace"],
                      "sql": "\n".join(sql),
                      "names": db,
                      "retain": {"dataPV": "candidate-pg-data", "backupPV": "candidate-pg-backups", "policy": "Retain"}},
        "conflicts": {"checkedPaths": data["reserved"]["paths"], "checkedPV": pv_names,
                      "existingPV": sorted(reserved_pv), "result": "clear"},
    }
    return document


def render_postgres(document, data):
    storage = data["databaseStorage"]
    namespace = data["namespace"]
    digest = "public.ecr.aws/docker/library/postgres@sha256:e3d24f6906d0760bf4da0dae872415391ededefad23fd471c47dc53b0ddf3c42"
    docs = []
    for name, path, capacity in ((storage["dataPV"], storage["dataPath"], storage["capacity"]),
                                 (storage["backupPV"], storage["backupPath"], "50Gi")):
        docs += [
            {"apiVersion": "v1", "kind": "PersistentVolume",
             "metadata": {"name": name, "labels": {"app.kubernetes.io/managed-by": "lab-storage"}},
             "spec": {"capacity": {"storage": capacity}, "accessModes": ["ReadWriteOnce"], "storageClassName": "",
                      "persistentVolumeReclaimPolicy": "Retain", "claimRef": {"namespace": namespace, "name": name},
                      "local": {"path": path},
                      "nodeAffinity": {"required": {"nodeSelectorTerms": [{"matchExpressions": [
                          {"key": "kubernetes.io/hostname", "operator": "In", "values": ["lab-control-01"]}]}]}}}},
            {"apiVersion": "v1", "kind": "PersistentVolumeClaim",
             "metadata": {"name": name, "namespace": namespace},
             "spec": {"accessModes": ["ReadWriteOnce"], "storageClassName": "", "volumeName": name,
                      "resources": {"requests": {"storage": capacity}}}}]
    docs += [
        {"apiVersion": "v1", "kind": "Service", "metadata": {"name": "postgres", "namespace": namespace},
         "spec": {"selector": {"app.kubernetes.io/name": "postgres"},
                  "ports": [{"name": "postgres", "port": 5432, "targetPort": 5432}]}},
        {"apiVersion": "apps/v1", "kind": "StatefulSet", "metadata": {"name": "postgres", "namespace": namespace},
         "spec": {"serviceName": "postgres", "replicas": 1,
                  "selector": {"matchLabels": {"app.kubernetes.io/name": "postgres"}},
                  "template": {"metadata": {"labels": {"app.kubernetes.io/name": "postgres"}},
                               "spec": {"nodeSelector": {"kubernetes.io/hostname": "lab-control-01"},
                                        "tolerations": [{"key": "node-role.kubernetes.io/control-plane", "operator": "Exists", "effect": "NoSchedule"}],
                                        "securityContext": {"runAsNonRoot": True, "runAsUser": 999, "runAsGroup": 999, "fsGroup": 999},
                                        "containers": [{"name": "postgres", "image": digest, "imagePullPolicy": "IfNotPresent",
                                                        "args": ["postgres", "-c", "max_connections=200"],
                                                        "env": [{"name": "PGDATA", "value": "/var/lib/postgresql/18/docker"},
                                                                {"name": "POSTGRES_USER", "valueFrom": {"secretKeyRef": {"name": "candidate-postgres-auth", "key": "POSTGRES_USER"}}},
                                                                {"name": "POSTGRES_PASSWORD", "valueFrom": {"secretKeyRef": {"name": "candidate-postgres-auth", "key": "POSTGRES_PASSWORD"}}},
                                                                {"name": "POSTGRES_DB", "valueFrom": {"secretKeyRef": {"name": "candidate-postgres-auth", "key": "POSTGRES_DB"}}}],
                                                        "ports": [{"name": "postgres", "containerPort": 5432}],
                                                        "volumeMounts": [{"name": "data", "mountPath": "/var/lib/postgresql"},
                                                                         {"name": "run", "mountPath": "/var/run/postgresql"},
                                                                         {"name": "tmp", "mountPath": "/tmp"}],
                                                        "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}, "readOnlyRootFilesystem": True}}],
                                        "volumes": [{"name": "data", "persistentVolumeClaim": {"claimName": storage["dataPV"]}},
                                                    {"name": "run", "emptyDir": {"sizeLimit": "64Mi"}},
                                                    {"name": "tmp", "emptyDir": {"sizeLimit": "256Mi"}}]}}}}]
    import yaml as _yaml
    return _yaml.safe_dump_all(docs, sort_keys=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--outdir", help="also write storage/executor/acceptance/volumes files")
    args = parser.parse_args()
    data = load(args.inputs)
    document = render(data)
    body = json.dumps(document, indent=1, sort_keys=True) + "\n"
    output = Path(args.output)
    if output.exists(): raise SystemExit("output exists; refusing to overwrite")
    output.write_text(body)
    if args.outdir:
        extra = Path(args.outdir)
        if extra.exists(): raise SystemExit("outdir exists; refusing to overwrite")
        extra.mkdir(parents=True, mode=0o700)
        if not document["executable"]:
            (extra / "plan.json").write_text(json.dumps(document, indent=1) + "\n")
            return 3
        def write(name, value):
            (extra / name).write_text((value if isinstance(value, str) else json.dumps(value, indent=1)) + "\n")
        write("plan.json", document)
        base = document.get("storageConfig")
        write("storage.json", base if base else document["storagePlan"])
        if base:
            storage = dict(base); users = storage.pop("users")
            write("executor.json", {"version": 1, "storage": storage,
                  "stateDir": "/var/lib/lab-storage-r8", "kubectl": "/usr/local/bin/kubectl",
                  "kubeconfig": "/etc/lab-storage/kubeconfig", "helper": "/opt/lab-storage/releases/current/quota-helper",
                  "device": "/dev/sda1", "socket": "/run/lab-storage/executor.sock", "tokenFile": "/etc/lab-storage/token",
                  "allowedPeerUids": [0], "defaultInodeLimit": 1000000, "minimumQuotaMib": 1024,
                  "timeoutSeconds": 120, "trustedUid": 0, "applyPublicClaims": True,
                  "nfsExport": {"enabled": True, "exportsFile": "/etc/exports.d/lab-pilot-r8.exports"},
                  "runner": {"endpoint": "https://lab-api.invalid", "tokenFile": "/etc/lab-storage/runner-token",
                             "runnerId": "lab-storage-r8", "pollSeconds": 5, "leaseSeconds": 60, "caFile": None}})
            write("acceptance.json", {"version": 1, "purpose": "acceptance", **storage, "users": users})
        volumes = []
        for home in document["homes"]:
            labels = {"app.kubernetes.io/managed-by": "lab-storage-v1", "lab.example/owner-id": home["coder_user_id"]}
            volumes += [
                {"apiVersion": "v1", "kind": "PersistentVolume", "metadata": {"name": home["volume"], "labels": labels},
                 "spec": {"capacity": {"storage": home["capacity"]}, "accessModes": ["ReadWriteMany"], "volumeMode": "Filesystem",
                          "storageClassName": "", "persistentVolumeReclaimPolicy": "Retain",
                          "claimRef": {"namespace": home["namespace"], "name": home["claim"]},
                          "mountOptions": ["nfsvers=4.1", "hard", "sec=sys"],
                          "csi": {"driver": "nfs.csi.k8s.io", "volumeHandle": "r8#home-" + home["claim"], "readOnly": False,
                                  "volumeAttributes": {"server": base["nfs_server"], "share": base["storage_root"] + "/users/" + home["claim"].split("-", 1)[1] + "/home", "mountPermissions": "0"}}}},
                {"apiVersion": "v1", "kind": "PersistentVolumeClaim", "metadata": {"name": home["claim"], "namespace": home["namespace"], "labels": labels},
                 "spec": {"accessModes": ["ReadWriteMany"], "volumeMode": "Filesystem", "storageClassName": "",
                          "volumeName": home["volume"], "resources": {"requests": {"storage": home["capacity"]}}}}]
        write("volumes.json", {"apiVersion": "v1", "kind": "List", "items": volumes})
        write("postgres.yaml", render_postgres(document, data))
    print(json.dumps({"executable": document["executable"], "blockedReason": document["blockedReason"],
                      "homes": len(document["homes"]), "output": str(output),
                      "sha256": hashlib.sha256(body.encode()).hexdigest()}))
    return 0 if document["executable"] else 3


if __name__ == "__main__":
    sys.exit(main())

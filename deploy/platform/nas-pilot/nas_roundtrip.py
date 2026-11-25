#!/usr/bin/env python3
"""Isolated NAS backup/restore trial. Without --execute, only inspect the plan."""
import argparse
import copy
import datetime
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.parse import parse_qs, urlsplit

NS = "lab-longhorn-nas-test"
LABELS = {"app.kubernetes.io/part-of": "lab-nas-r22"}
ENV = os.environ.copy()
for key in ("NO_PROXY", "no_proxy"):
    ENV[key] = ENV.get(key, "") + ",lab-k8s-api"


def kube(args, body=None, timeout=25):
    r = subprocess.run(["kubectl", "--request-timeout=12s", *args], env=ENV, text=True,
                       input=json.dumps(body) if body is not None else None,
                       capture_output=True, timeout=timeout)
    if r.returncode:
        raise ValueError(r.stderr.strip() or "Kubernetes request failed")
    return r.stdout


def get(kind, name, namespace=None):
    return json.loads(kube((["-n", namespace] if namespace else []) + ["get", kind, name, "-o", "json"]))


def present(kind, name, namespace=None):
    return bool(kube((["-n", namespace] if namespace else []) +
                     ["get", kind, name, "--ignore-not-found", "-o", "name"]).strip())


def wait_for(fn, seconds=240):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        result = fn()
        if result:
            return result
        time.sleep(3)
    raise TimeoutError("phase timed out; keep trial resources and inspect evidence")


def preserve(plan):
    target = get("backuptargets.longhorn.io", "default", "longhorn-system")
    if target["spec"]["backupTargetURL"] != plan["preserved_default_url"]:
        raise ValueError("old default backup target changed")
    formal = get("storageclass", "lab-home-longhorn")
    if formal["metadata"]["uid"] != plan["formal_class_uid"] or formal.get("parameters") != plan["formal_class_parameters"]:
        raise ValueError("formal Home class changed")
    for row in plan["preserved_claims"]:
        claim = get("pvc", row["name"], row["namespace"])
        if claim["metadata"]["uid"] != row["uid"] or claim["spec"] != row["spec"]:
            raise ValueError("an existing claim changed")
    for row in plan["preserved_running_pods"]:
        pod = get("pod", row["name"], row["namespace"])
        if pod["metadata"]["uid"] != row["uid"] or not any(
                c["type"] == "Ready" and c["status"] == "True"
                for c in pod.get("status", {}).get("conditions", [])):
            raise ValueError("the existing workspace is no longer ready")


def preflight(bundle):
    plan = json.loads((bundle / "PLAN.json").read_text())
    if (plan["stage"] != "isolated-nas-roundtrip" or plan["namespace"] != NS
            or plan["logical_bytes"] != 2 * 1024**3 or plan["home_changes"]):
        raise ValueError("unexpected trial scope")
    url = urlsplit(plan["nas_url"])
    if url.scheme != "nfs" or url.hostname != "192.168.1.201" or url.path != "/nas/longhorn-backup":
        raise ValueError("unexpected NAS destination")
    if any(present(kind, name, namespace) for kind, name, namespace in [
            ("namespace", NS, None), ("backuptargets.longhorn.io", "nas-main", "longhorn-system"),
            ("storageclass", "lab-home-longhorn-nas-test", None),
            ("storageclass", "lab-home-longhorn-nas-restore-test", None),
            ("snapshots.longhorn.io", "r22-nas-source-snapshot", "longhorn-system"),
            ("backups.longhorn.io", "r22-nas-source-backup", "longhorn-system")]):
        raise ValueError("trial names already exist; inspect instead of overwriting/restarting")
    preserve(plan)
    return plan


def record(bundle, name, value):
    (bundle / "checks" / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")


def create(bundle, obj):
    name = obj["kind"].lower() + "-" + obj["metadata"]["name"]
    (bundle / "objects" / (name + ".json")).write_text(json.dumps(obj, indent=2) + "\n")
    return json.loads(kube(["create", "-f", "-", "-o", "json"], body=obj))


def pod_ready(name):
    pod = get("pod", name, NS)
    return pod if any(c["type"] == "Ready" and c["status"] == "True"
                      for c in pod.get("status", {}).get("conditions", [])) else None


def exec_python(name, source):
    r = subprocess.run(["kubectl", "--request-timeout=0", "-n", NS, "exec", "-i", name,
                        "--", "/usr/bin/python3", "-"], env=ENV, text=True, input=source,
                       capture_output=True, timeout=20)
    if r.returncode:
        raise ValueError("trial file operation failed: " + r.stderr.strip())
    return json.loads(r.stdout)


def bound(name):
    claim = get("pvc", name, NS)
    return claim if claim.get("status", {}).get("phase") == "Bound" else None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle", type=Path, required=True)
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()
    bundle = args.bundle.resolve()
    try:
        plan = preflight(bundle)
        if not args.execute:
            print(json.dumps({"checked": True, "executed": False, "logical_gib": 2}))
            return 0
        print("creating independent NAS target and source trial", flush=True)
        for obj in json.loads((bundle / "setup.json").read_text()):
            create(bundle, obj)
        target = wait_for(lambda: (t if (t := get("backuptargets.longhorn.io", "nas-main", "longhorn-system"))
                                  .get("status", {}).get("available") else None))
        record(bundle, "target-ready", target)
        source = wait_for(lambda: bound("nas-source"))
        pv = get("pv", source["spec"]["volumeName"])
        handle = pv["spec"]["csi"]["volumeHandle"]
        volume = get("volumes.longhorn.io", handle, "longhorn-system")
        if volume["spec"].get("backupTargetName") != "nas-main":
            raise ValueError("source Volume does not select nas-main")
        writer = wait_for(lambda: pod_ready("nas-source-writer"))
        before = plan["before_marker"]
        record(bundle, "source-before-backup", exec_python("nas-source-writer",
            "import os,json\np='/home/lh-test/marker.txt'\n"
            + "with open(p,'w') as f: f.write(" + repr(before) + "); f.flush(); os.fsync(f.fileno())\n"
            + "print(json.dumps({'marker':open(p).read(),'uid':os.stat(p).st_uid}))\n"))
        snapshot_name, backup_name = "r22-nas-source-snapshot", "r22-nas-source-backup"
        create(bundle, {"apiVersion": "longhorn.io/v1beta2", "kind": "Snapshot",
               "metadata": {"name": snapshot_name, "namespace": "longhorn-system", "labels": LABELS},
               "spec": {"volume": handle, "createSnapshot": True}})
        snap = wait_for(lambda: (s if (s := get("snapshots.longhorn.io", snapshot_name, "longhorn-system"))
                                .get("status", {}).get("readyToUse") else None))
        record(bundle, "snapshot-ready", snap)
        create(bundle, {"apiVersion": "longhorn.io/v1beta2", "kind": "Backup",
               "metadata": {"name": backup_name, "namespace": "longhorn-system", "labels": LABELS},
               "spec": {"snapshotName": snapshot_name, "backupMode": "full"}})

        def completed():
            obj = get("backups.longhorn.io", backup_name, "longhorn-system")
            s = obj.get("status", {})
            if s.get("error"):
                raise ValueError("NAS backup failed: " + str(s["error"]))
            return obj if (s.get("state") == "Completed" and s.get("progress") == 100
                           and s.get("lastSyncedAt") and s.get("backupCreatedAt") and s.get("url")) else None

        print("waiting for real NAS backup completion", flush=True)
        backup = wait_for(completed, seconds=360)
        record(bundle, "backup-completed", backup)
        backup_url = backup["status"]["url"]
        parsed = urlsplit(backup_url)
        if (parsed.hostname != "192.168.1.201" or parsed.path != "/nas/longhorn-backup"
                or parse_qs(parsed.query).get("volume") != [handle]):
            raise ValueError("completed backup URL is not this NAS/source volume")
        after = plan["after_marker"]
        exec_python("nas-source-writer", "import os,json\np='/home/lh-test/marker.txt'\n"
                    + "with open(p,'w') as f: f.write(" + repr(after) + "); f.flush(); os.fsync(f.fileno())\n"
                    + "print(json.dumps({'marker':open(p).read()}))\n")
        restore_class = copy.deepcopy(json.loads((bundle / "restore-class.json").read_text()))
        restore_class["parameters"]["fromBackup"] = backup_url
        create(bundle, restore_class)
        for obj in json.loads((bundle / "restore.json").read_text()):
            create(bundle, obj)
        restored = wait_for(lambda: bound("nas-restored"))
        if restored["metadata"]["uid"] == source["metadata"]["uid"] or restored["spec"]["volumeName"] == source["spec"]["volumeName"]:
            raise ValueError("restore did not create an independent claim/volume")
        print("waiting for independent restore and comparing marker", flush=True)
        reader = wait_for(lambda: pod_ready("nas-restore-reader"), seconds=360)
        proof = exec_python("nas-restore-reader", "import json\nprint(json.dumps({'marker':open('/home/lh-test/marker.txt').read()}))\n")
        original = exec_python("nas-source-writer", "import json\nprint(json.dumps({'marker':open('/home/lh-test/marker.txt').read()}))\n")
        if proof["marker"] != before or original["marker"] != after:
            raise ValueError("restored marker is not the backup-time version")
        preserve(plan)
        # Delete only the two exact trial Pod instances; retain both claims/backups.
        for pod in [writer, reader]:
            name, uid = pod["metadata"]["name"], pod["metadata"]["uid"]
            current = get("pod", name, NS)
            if current["metadata"]["uid"] != uid:
                raise ValueError("trial Pod identity changed before cleanup")
            kube(["-n", NS, "delete", "pod", name, "--wait=false"])
        result = {"passed": True, "target": "nas-main", "backup_url": backup_url,
                  "backup_completed_at": backup["status"]["backupCreatedAt"],
                  "independent_restore_marker_matches": True, "logical_gib_retained": 2,
                  "existing_resources_preserved": True, "home_migrated": False}
        record(bundle, "result", result)
        print(json.dumps(result), flush=True)
        return 0
    except (ValueError, OSError, KeyError, TimeoutError, subprocess.SubprocessError) as exc:
        record(bundle, "failure", {"error": str(exc), "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                                    "action": "preserve resources; inspect before resuming"})
        print("NAS trial stopped: " + str(exc), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

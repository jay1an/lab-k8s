"""Administrator entry point for the storage executor.

Nothing here is exposed to end users: the CLI runs as root on the control node,
and the service only accepts the narrow API over a mode-0600 Unix socket.
"""
import argparse
import json
import os
from pathlib import Path
import sys

from . import api, config as config_module, kube, model, provisioner, runner
from .compat import storage
import nfs_export


def _context(path):
    c = config_module.load(path)
    if os.geteuid() != c["trustedUid"] and c["trustedUid"] == 0:
        raise SystemExit("must run as root (the quota helper and home directories are root protected)")
    backend = storage.LinuxQuota(c["helper"], c["device"])
    tree = storage.Tree(c["trustedUid"])
    client = kube.Kubectl(c["kubectl"], c["kubeconfig"])
    exporter = None
    if c["nfsExport"]["enabled"]:
        exporter = nfs_export.ExportManager(c["nfsExport"]["exportsFile"], execute=True)
    return c, provisioner.Provisioner(c, backend, tree, client, exporter=exporter)


def _print(document):
    print(json.dumps(document, indent=2, sort_keys=True))


def _preflight(c, client, users):
    results = []
    for user in users:
        namespace = "coder-u-" + user
        owner = model.id32(user)
        claim, volume = "home-" + owner, "lab-home-" + owner
        entry = {"coder_user_id": user, "namespace": namespace, "claim": claim, "volume": volume}
        try:
            entry["namespaceOwnerMatches"] = client.namespace_owner(namespace) == user
        except kube.KubeError as error:
            entry.update({"namespaceOwnerMatches": False, "namespaceError": str(error), "ready": False})
            results.append(entry)
            continue
        try:
            object_ = client.get("PersistentVolumeClaim", claim, namespace)
        except kube.KubeError:
            object_ = None
        entry["claimExists"] = object_ is not None
        entry["claimBound"] = bool(object_ and _dig_phase(object_) == "Bound")
        entry["claimVolumeMatches"] = bool(object_ and _dig_volume(object_) == volume)
        try:
            capacity = kube.quantity_bytes((object_ or {}).get("spec", {}).get("resources", {}).get("requests", {}).get("storage", "0"))
        except (TypeError, ValueError):
            capacity = 0
        entry["claimCapacityNonzero"] = capacity > 0
        pv = None
        try:
            pv = client.get("PersistentVolume", volume) if entry["claimVolumeMatches"] else None
        except kube.KubeError:
            pv = None
        entry["volumeRetain"] = bool(pv and pv.get("spec", {}).get("persistentVolumeReclaimPolicy") == "Retain")
        entry["bindingsReady"] = all((entry["namespaceOwnerMatches"], entry["claimExists"],
                                     entry["claimBound"], entry["claimVolumeMatches"],
                                     entry["claimCapacityNonzero"], entry["volumeRetain"]))
        entry["ready"] = entry["bindingsReady"]
        results.append(entry)
    return results


def _dig_phase(obj):
    return (obj.get("status") or {}).get("phase")


def _dig_volume(obj):
    return (obj.get("spec") or {}).get("volumeName")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve", help="run the Unix-socket provisioning service")
    runner_command = commands.add_parser("runner", help="pull tasks from the Lab API queue and report results")
    runner_command.add_argument("--once", action="store_true", help="process one lease and exit")
    commands.add_parser("verify", help="read-only host/storage preflight")
    provision = commands.add_parser("provision", help="run one idempotent provisioning task")
    provision.add_argument("--task-id", required=True)
    provision.add_argument("--user-id", required=True)
    provision.add_argument("--username", required=True)
    provision.add_argument("--quota-mib", type=int, required=True)
    preflight = commands.add_parser("preflight", help="read-only ownership/claim preflight for candidate users")
    preflight.add_argument("--user-id", action="append", required=True)
    status = commands.add_parser("status", help="read a binding and its last task")
    status.add_argument("--user-id", required=True)
    legacy = commands.add_parser("record-legacy", help="record an existing pilot binding without touching data")
    legacy.add_argument("--record", type=Path, required=True)
    commands.add_parser("bindings", help="list managed bindings without paths or credentials")
    args = parser.parse_args(argv)

    if args.command == "verify":
        c = config_module.load(args.config)
        # Reuse the reviewed read-only host preflight from the storage tooling.
        from .compat import portal_storage
        report = portal_storage().host_preflight(c["storage"]["mountpoint"], Path(c["helper"]),
                                                 expected_uuid=c["storage"]["filesystem_uuid"])
        _print(report)
        return 0 if report["hostQuotaReady"] else 1

    if args.command == "preflight":
        c = config_module.load(args.config)
        client = kube.Kubectl(c["kubectl"], c["kubeconfig"])
        report = {"users": _preflight(c, client, args.user_id)}
        _print(report)
        return 0 if all(item["ready"] for item in report["users"]) else 1

    c, service = _context(args.config)
    if args.command == "serve":
        api.serve(service, c["socket"], c["tokenFile"], c["allowedPeerUids"])
        return 0
    if args.command == "runner":
        return runner.serve(c, service, once=args.once)
    if args.command == "provision":
        _print(service.provision({"task_id": args.task_id, "coder_user_id": args.user_id,
                                  "username": args.username, "quota_mib": args.quota_mib}))
        return 0
    if args.command == "status":
        _print(service.status(args.user_id))
        return 0
    if args.command == "record-legacy":
        _print(service.record_legacy(json.loads(args.record.read_text())))
        return 0
    if args.command == "bindings":
        registry = service._registry()
        document = registry.load()
        _print({"managed": [{"coder_user_id": key, "uid": user["uid"], "project_id": user["project_id"],
                             "quota_mib": user["quota_mib"], "state": user["state"]}
                            for key, user in sorted(document["users"].items())],
                "imported": [{"coder_user_id": key, "note": value["note"]}
                             for key, value in sorted(document["imported"].items())]})
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())

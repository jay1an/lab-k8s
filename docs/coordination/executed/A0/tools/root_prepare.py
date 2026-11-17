#!/usr/bin/env python3
"""Check by default; --prepare creates only the approved new candidate directories."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    bundle = Path(__file__).resolve().parent.parent
    plan = json.loads((bundle / "PLAN.json").read_text())
    assert socket.gethostname() == plan["host"], "wrong host"
    env = {k: v for k, v in os.environ.items() if k.lower() not in {"http_proxy", "https_proxy", "all_proxy"}}

    def command(argv, **kwargs):
        return subprocess.run(argv, env=env, capture_output=True, text=True, check=True, timeout=45, **kwargs)

    kube = ["kubectl", "--kubeconfig", plan["kubeconfig"], "--request-timeout=10s"]
    system = json.loads(command(kube + ["get", "namespace", "kube-system", "-o", "json"]).stdout)
    assert system["metadata"]["uid"] == plan["kube_system_uid"], "wrong cluster"
    mount = json.loads(command(["findmnt", "--json", "--target", plan["data_mount"],
                                "--output", "TARGET,SOURCE,FSTYPE,UUID,OPTIONS"]).stdout)["filesystems"][0]
    assert mount["target"] == plan["data_mount"] and mount["source"] == plan["data_device"]
    assert mount["fstype"] == plan["data_fstype"] and mount["uuid"] == plan["data_uuid"]
    assert "prjquota" in mount["options"].split(","), "unexpected data mount options"
    new_root = Path(plan["new_root"])
    assert not new_root.exists() and not new_root.is_symlink(), "candidate root already exists; stop for inspection"
    assert shutil.disk_usage(plan["data_mount"]).free > 72 * 1024 ** 3, "less than 72GiB free on data filesystem"
    for obj in plan["objects"]:
        if obj["kind"] not in ["Namespace", "PersistentVolume"]:
            continue
        result = command(kube + ["get", obj["kind"], obj["name"], "--ignore-not-found", "-o", "json"])
        assert not result.stdout.strip(), "candidate object already exists: " + obj["kind"] + "/" + obj["name"]
    source = Path(plan["source_release"])
    assert hashlib.sha256((source / "SHA256SUMS").read_bytes()).hexdigest() == plan["source_sha256sums_sha256"]
    command(["sha256sum", "--check", "--status", "SHA256SUMS"], cwd=source)
    command(["sha256sum", "--check", "--status", "SHA256SUMS"], cwd=bundle)
    pack = Path(plan["runtime_pack_source"])
    assert pack.is_dir() and not any(p.is_symlink() for p in pack.rglob("*")), "unexpected runtime symlink"
    summary = {"host": plan["host"], "cluster_matches": True, "data_filesystem_matches": True,
               "candidate_objects_absent": True, "candidate_root_absent": True,
               "source_checksums_passed": True, "mode": "prepare" if args.prepare else "check",
               "cluster_write": False, "new_paths": plan["paths"]}
    if not args.prepare:
        summary.update({"filesystem_write": False, "runtime_cache_check": "requires_root_in_prepare_mode"})
        print(json.dumps(summary, indent=2))
        return
    assert os.getuid() == 0, "--prepare requires the user's administrator terminal"
    ready = command(["ctr", "--namespace", "k8s.io", "images", "check", "--quiet"])
    assert plan["postgres_image"] in ready.stdout.splitlines(), "pinned PG image is not ready in node cache; no directories created"
    new_root.mkdir(mode=0o755)
    for key in ["database", "backup"]:
        path = Path(plan["paths"][key])
        assert path.parent == new_root and not path.exists()
        path.mkdir(mode=0o700)
        os.chown(path, plan["pg_uid"], plan["pg_gid"])
    destination = Path(plan["paths"]["runtime_pack"])
    assert destination.parent == new_root and not destination.exists()
    shutil.copytree(pack, destination)
    for path in destination.rglob("*"):
        if path.is_dir():
            path.chmod(0o555)
        elif path.is_file():
            path.chmod(0o555 if path.stat().st_mode & 0o111 else 0o444)
        else:
            raise RuntimeError("unexpected file type in copied runtime pack")
    destination.chmod(0o555)
    command(["sha256sum", "--check", "--status", "SHA256SUMS"], cwd=destination)
    summary.update({"filesystem_write": True, "runtime_cache_check": "pinned_PG_ready",
                    "runtime_pack_copied_and_verified": True, "database_owner_uid": plan["pg_uid"]})
    result = bundle / "evidence" / "root-prepared.json"
    assert not result.exists(), "refuse to replace an execution record"
    result.write_text(json.dumps(summary, indent=2) + "\n")
    result.chmod(0o600)
    os.chown(result, plan["bundle_owner_uid"], plan["bundle_owner_gid"])
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

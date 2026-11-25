#!/usr/bin/env python3
"""Prepare the approved Longhorn pilot hosts; defaults to a read-only check."""
import argparse
import copy
import json
import os
import pathlib
import platform
import shutil
import socket
import subprocess
import tarfile

NODES = {
    "lab-control-01": ("nas", "885c6f80-ad07-4926-a066-46a997e380d8"),
    "lab-t4-01": ("compute", "e69ede81-81a1-4cd4-84e8-53b8fd58148c"),
    "lab-t4-02": ("compute", "c3e7aa37-0c6a-4b76-85f3-e8c98eb691c6"),
}
EXPORT = "/data/lab-longhorn-backup 192.168.1.210/32(rw,sync,no_subtree_check,no_root_squash) 192.168.1.211/32(rw,sync,no_subtree_check,no_root_squash)\n"


def run(argv, **kwargs):
    return subprocess.run(argv, check=True, text=True, **kwargs)


def validate_mount(mount, expected_uuid):
    if mount.get("target") != "/data" or mount.get("uuid") != expected_uuid:
        raise ValueError("/data must be the registered mounted data SSD; root fallback is refused")
    if mount.get("fstype") != "ext4" or "rw" not in mount.get("options", "").split(","):
        raise ValueError("the registered /data ext4 filesystem must be writable")


def installed(package):
    result = subprocess.run(["dpkg-query", "-W", "-f=${Status}", package], text=True, capture_output=True)
    return result.returncode == 0 and result.stdout.strip() == "install ok installed"


def verify_nfs_listener():
    # The dedicated firewall permits compute clients, not the NAS connecting
    # back to its own LAN address. Verify the local listener without weakening
    # that policy; the actual client path is checked by Longhorn BackupTarget.
    result = run(["ss", "-H", "-lnt", "( sport = :2049 )"], capture_output=True)
    endpoints = {"192.168.1.205:2049", "0.0.0.0:2049", "[::]:2049", "*:2049"}
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) >= 4 and fields[0] == "LISTEN" and fields[3] in endpoints:
            return
    raise ValueError("NFS is not listening on the registered NAS address and TCP port 2049")


def inspect(bundle, role):
    host = socket.gethostname().split(".")[0]
    if host not in NODES or NODES[host][0] != role:
        raise ValueError("this role is not allowed on host " + host)
    if platform.machine() != "x86_64":
        raise ValueError("the prepared images require amd64")
    os_release = pathlib.Path("/etc/os-release").read_text()
    if 'ID=ubuntu' not in os_release or 'VERSION_ID="24.04"' not in os_release:
        raise ValueError("this package is prepared for the existing Ubuntu 24.04 hosts")
    if pathlib.Path("/data").is_symlink():
        raise ValueError("/data must not be a symbolic link")
    result = run(["findmnt", "--json", "--target", "/data", "--output", "TARGET,UUID,FSTYPE,OPTIONS"], capture_output=True)
    mounts = json.loads(result.stdout).get("filesystems", [])
    if len(mounts) != 1:
        raise ValueError("unable to identify the /data mount")
    validate_mount(mounts[0], NODES[host][1])
    config = json.loads((bundle / "inputs.json").read_text())
    missing = []
    if role == "compute":
        for item in config["images"]:
            path = bundle / "images" / item["file"]
            if pathlib.Path(item["file"]).name != item["file"] or not path.is_file() or path.stat().st_size == 0:
                raise ValueError("missing prepared image archive: " + item["file"])
        missing = [p for p in ("open-iscsi", "nfs-common") if not installed(p)]
    else:
        if not shutil.which("exportfs"):
            raise ValueError("the existing NFS server tools must be present")
        run(["systemctl", "is-active", "--quiet", "nfs-server"])
    return {"host": host, "role": role, "data_uuid": NODES[host][1], "mount_verified": True,
            "missing_packages": missing, "images": len(config["images"]) if role == "compute" else 0}


def managed_directory(path, host, data_uuid):
    path = pathlib.Path(path)
    marker = path / ".lab-longhorn-pilot.json"
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise ValueError("the dedicated storage path is not a normal directory")
    expected = {"host": host, "data_uuid": data_uuid, "managed_by": "lab-longhorn-pilot"}
    if path.exists():
        if path.stat().st_dev != pathlib.Path("/data").stat().st_dev:
            raise ValueError("the dedicated directory must stay on the verified data mount")
        if path.stat().st_uid != 0:
            raise ValueError("an existing non-root-owned directory will not be adopted")
        if marker.exists():
            if marker.is_symlink() or json.loads(marker.read_text()) != expected:
                raise ValueError("the existing storage registration does not match this host")
            return
        if any(path.iterdir()):
            raise ValueError("an unregistered nonempty directory will not be adopted")
    else:
        path.mkdir(mode=0o750)
    marker.write_text(json.dumps(expected) + "\n")
    marker.chmod(0o600)


def install_missing(bundle, missing):
    if not missing:
        return
    state = pathlib.Path("/var/lib/lab-longhorn-pilot/apt")
    (state / "lists/partial").mkdir(parents=True, exist_ok=True)
    (state / "archives/partial").mkdir(parents=True, exist_ok=True)
    options = ["-o", "Dir::Etc::sourcelist=" + str(bundle / "apt/sources.list"),
               "-o", "Dir::Etc::sourceparts=-", "-o", "Dir::State::lists=" + str(state / "lists"),
               "-o", "Dir::Cache::archives=" + str(state / "archives"),
               "-o", "Acquire::http::Proxy=DIRECT", "-o", "Acquire::https::Proxy=DIRECT",
               "-o", "Acquire::http::Dl-Limit=4800", "-o", "Acquire::https::Dl-Limit=4800",
               "-o", "Acquire::Retries=1", "-o", "Acquire::https::Timeout=30"]
    env = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
    env["DEBIAN_FRONTEND"] = "noninteractive"
    run(["apt-get", *options, "update"], env=env)
    run(["apt-get", *options, "--assume-yes", "--no-install-recommends", "--no-upgrade", "install", *missing], env=env)


def ctr_args(address=None):
    return ["ctr", "--address", address] if address else ["ctr"]


def import_args(archive, item, address=None, no_unpack=False):
    args = [*ctr_args(address), "-n", "k8s.io", "images", "import", "--digests"]
    if no_unpack:
        args += ["--no-unpack"]
    if item.get("base_name"):
        args += ["--base-name", item["base_name"]]
    return [*args, str(archive)]


def oci_members(members):
    """Keep OCI archive entries, excluding Docker auto-detection scratch files."""
    out = []
    for member in members:
        name = member.name.removeprefix("./")
        parts = pathlib.PurePosixPath(name).parts
        if name in ("oci-layout", "index.json", "blobs") or name.startswith("blobs/"):
            if name.startswith("/") or ".." in parts or not (member.isfile() or member.isdir()):
                raise ValueError("invalid OCI archive entry: " + member.name)
            normalized = copy.copy(member)
            normalized.name = name
            out.append((member, normalized))
    return out


def import_archive(archive, item, address=None, no_unpack=False):
    with tarfile.open(archive) as source:
        members = source.getmembers()
        names = {m.name.removeprefix("./") for m in members}
        if not {"oci-layout", "index.json"}.issubset(names):
            return run(import_args(archive, item, address, no_unpack))
        kept = oci_members(members)
        args = import_args("-", item, address, no_unpack)
        process = subprocess.Popen(args, stdin=subprocess.PIPE)
        try:
            # A root manifest.json object from the downloader makes ctr detect
            # Docker format. Stream only standard OCI members, without modifying
            # or recopying the already transferred archive.
            with tarfile.open(fileobj=process.stdin, mode="w|") as output:
                for original, normalized in kept:
                    if original.isfile():
                        with source.extractfile(original) as content:
                            output.addfile(normalized, content)
                    else:
                        output.addfile(normalized)
            process.stdin.close()
            status = process.wait()
            if status:
                raise subprocess.CalledProcessError(status, args)
        except BaseException:
            try:
                process.stdin.close()
            except OSError:
                pass
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            raise


def image_with_digest(table, digest):
    for row in table.splitlines():
        fields = row.split()
        if len(fields) >= 3 and fields[2] == digest:
            return fields[0]
    return None


def ensure_image_references(items, address=None):
    prefix = [*ctr_args(address), "-n", "k8s.io", "images"]
    present = set(run([*prefix, "list", "--quiet"], capture_output=True).stdout.splitlines())
    for item in items:
        if item["ref"] not in present and item.get("base_name") and "@sha256:" in item["ref"]:
            table = run([*prefix, "list"], capture_output=True).stdout
            source = image_with_digest(table, item["ref"].split("@", 1)[1])
            if source:
                run([*prefix, "tag", source, item["ref"]])
    present = set(run([*prefix, "list", "--quiet"], capture_output=True).stdout.splitlines())
    absent = [x["ref"] for x in items if x["ref"] not in present]
    if absent:
        raise ValueError("import finished but expected image references are absent: " + ", ".join(absent))


def prepare(bundle, role):
    if os.geteuid() != 0:
        raise ValueError("--execute requires sudo in the operator terminal")
    report = inspect(bundle, role)  # All host/mount/archive checks precede mutations.
    if role == "compute":
        install_missing(bundle, report["missing_packages"])
        run(["modprobe", "iscsi_tcp"])
        run(["systemctl", "enable", "--now", "iscsid"])
        run(["systemctl", "is-active", "--quiet", "iscsid"])
        for command in ("mount.nfs", "iscsiadm", "ctr"):
            if not shutil.which(command):
                raise ValueError("required command unavailable: " + command)
        version = run(["iscsiadm", "--version"], capture_output=True).stdout.strip()
        if "2.1.12" in version:
            raise ValueError("open-iscsi 2.1.12 requires a supported package version before Longhorn")
        report = inspect(bundle, role)  # Package installation may take time; recheck the mount before storage writes.
        managed_directory("/data/longhorn", report["host"], report["data_uuid"])
        items = json.loads((bundle / "inputs.json").read_text())["images"]
        present = set(run(["ctr", "-n", "k8s.io", "images", "list", "--quiet"], capture_output=True).stdout.splitlines())
        for item in items:
            if item["ref"] not in present:
                print("importing " + item["ref"], flush=True)
                import_archive(bundle / "images" / item["file"], item)
        ensure_image_references(items)
        report.update(node_prepared=True, images_verified=len(items), data_path="/data/longhorn")
    else:
        export = pathlib.Path("/etc/exports.d/lab-longhorn-backup.exports")
        if export.is_symlink() or (export.exists() and export.read_text() != EXPORT):
            raise ValueError("the dedicated export file already contains another configuration")
        managed_directory("/data/lab-longhorn-backup", report["host"], report["data_uuid"])
        if not export.exists():
            export.write_text(EXPORT)
            export.chmod(0o644)
        run(["exportfs", "-ra"])
        run(["systemctl", "is-active", "--quiet", "nfs-server"])
        verify_nfs_listener()
        report.update(nas_export_prepared=True, backup_path="/data/lab-longhorn-backup")
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle", required=True, type=pathlib.Path)
    ap.add_argument("--role", required=True, choices=("compute", "nas"))
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()
    try:
        bundle = args.bundle.resolve(strict=True)
        result = prepare(bundle, args.role) if args.execute else inspect(bundle, args.role)
    except (ValueError, OSError, subprocess.CalledProcessError, json.JSONDecodeError, tarfile.TarError) as exc:
        print("Host preparation stopped: " + str(exc), flush=True)
        return 1
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

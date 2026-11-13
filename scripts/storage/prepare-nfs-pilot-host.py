"""Verify a staged host bundle and explicitly import pilot images or prepare NFS."""

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile


ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "DEBIAN_FRONTEND": "noninteractive"}
CTR = ["ctr", "--namespace", "k8s.io", "images"]
CRI = ["crictl", "--image-endpoint", "unix:///run/containerd/containerd.sock", "inspecti"]
RULE = "lab-workspace-nfs-pilot"
NFT_TABLE = "lab_workspace_nfs_pilot"
GUARD_SERVICE = RULE + "-firewall.service"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(*args, capture=False):
    return subprocess.run([str(arg) for arg in args], check=True, env=ENV,
                          text=True, capture_output=capture).stdout


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(data)
    return result.hexdigest()


def verify(bundle, plan):
    require(plan["version"] == 1 and re.fullmatch(r"[a-z0-9-]+", plan["node"]), "invalid host plan")
    require(bool(plan["images"]), "host bundle must name its reviewed images")
    for name, expected in plan["files"].items():
        require(re.fullmatch(r"[a-zA-Z0-9_.%+:-]+", name) and name not in (".", ".."), "invalid bundle entry name")
        path = bundle / name
        require(path.is_file() and not path.is_symlink() and digest(path) == expected, "bundle checksum mismatch: " + name)
    for image in plan["images"]:
        require(image["archive"] in plan["files"], "unverified image archive")
        repo, expected = image["reference"].rsplit("@", 1)
        require(re.fullmatch(r"[a-z0-9.-]+(?:/[a-z0-9._-]+)+", repo) and image["tag"].startswith(repo + ":")
                and re.fullmatch(r"sha256:[0-9a-f]{64}", expected), "invalid image reference")
        with tarfile.open(bundle / image["archive"]) as archive:
            [descriptor] = json.load(archive.extractfile("index.json"))["manifests"]
            require(descriptor["digest"] == expected and descriptor["platform"] == {"architecture": "amd64", "os": "linux"},
                    "archive platform or digest mismatch")


def image_records():
    return {fields[0]: fields[2] for line in run(*CTR, "ls", capture=True).splitlines()[1:]
            if len(fields := line.split()) >= 3}


def import_images(bundle, images):
    for image in images:
        reference, tag = image["reference"], image["tag"]
        repo, expected = reference.rsplit("@", 1)
        before = image_records()
        require(all(before.get(name, expected) == expected for name in (reference, tag)),
                "containerd already has a conflicting image reference")
        if reference not in before:
            run(*CTR, "import", "--platform", "linux/amd64", "--digests", "--base-name", repo, bundle / image["archive"])
            after = image_records()
            if reference not in after:
                require(after.get(tag) == expected, "imported tag not found with expected manifest")
                run(*CTR, "tag", tag, reference)
        require(image_records().get(reference) == expected, "containerd digest verification failed")
        run(*CRI, reference, capture=True)
        print("CRI image verified: " + reference, flush=True)


def nfs_addresses(config):
    server = str(ipaddress.IPv4Address(config["nfs_server"]))
    clients = [ipaddress.IPv4Network(value, strict=True) for value in config["allowed_networks"]]
    require(config["purpose"] == "acceptance" and 1 <= len(clients) <= 4
            and all(net.prefixlen == 32 and str(net.network_address) != server for net in clients),
            "NFS trial requires isolated test identities and explicit worker /32s")
    return server, [str(net.network_address) for net in clients]


def exclusive_text(path, value):
    with path.open("x") as stream:
        stream.write(value)


def guard_rules(server, clients):
    return (
        f"table inet {NFT_TABLE} {{\n"
        "  chain inbound {\n"
        "    type filter hook input priority -5; policy accept;\n"
        f"    ip daddr {server} ip saddr {{ {', '.join(clients)} }} tcp dport 2049 accept\n"
        "    tcp dport 2049 drop\n"
        "  }\n"
        "}\n"
    )


def check_exports(output, config, clients):
    expected = {}
    for user in config["users"]:
        expected[config["storage_root"] + "/users/" + user["id"].replace("-", "") + "/home"] = {"rw", "root_squash"}
    for name in ("datasets", "models"):
        expected[config["storage_root"] + "/public/" + name] = {"ro", "root_squash", "all_squash"}
    actual = set()
    for line in output.splitlines():
        if not line.strip():
            continue
        path, *specs = line.split()
        require(path in expected and specs, "unexpected active NFS export path")
        for spec in specs:
            host, _, options = spec.partition("(")
            client = host.split("/", 1)[0]
            require(client in clients and expected[path] <= set(options.rstrip(")").split(",")),
                    "unexpected active NFS export client or protection")
            actual.add((path, client))
    require(actual == {(path, client) for path in expected for client in clients},
            "reviewed NFS exports are incomplete")


def require_owned(path, content):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022
            and path.read_text() == content, "existing pilot file differs: " + str(path))


PACKAGE_QUERY = ["dpkg-query", "-W", "-f=${db:Status-Status} ${Version}", "nfs-kernel-server"]


def package_state():
    return subprocess.run(PACKAGE_QUERY, env=ENV, capture_output=True, text=True).stdout.strip()


def install_nfs_package(package, version):
    before = package_state()
    if before != "installed " + version:
        require(before in ("", "not-installed"), "unexpected installed NFS package state")
        simulation = run("apt-get", "-s", "--no-install-recommends", "install", package, capture=True)
        require(re.findall(r"^Inst (\S+)", simulation, flags=re.M) == ["nfs-kernel-server"],
                "NFS package needs additional changes")
        run("dpkg", "--install", package)
    require(run(*PACKAGE_QUERY, capture=True).strip() == "installed " + version, "NFS package version did not verify")


def finish_nfs(package, plan, config, server, clients, journal):
    install_nfs_package(package, plan["nfsPackageVersion"])
    run("systemctl", "enable", "--now", "nfs-server.service")
    versions = set(Path("/proc/fs/nfsd/versions").read_text().split())
    require("+4.1" in versions and not {"+2", "+3", "+4.0"} & versions, "unexpected enabled NFS protocol")
    listeners = run("ss", "-H", "-lnt", "sport = :2049", capture=True).splitlines()
    require(listeners and all(line.split()[3] == server + ":2049" for line in listeners),
            "NFS is listening on an unexpected address")
    exported = run("exportfs", "-s", capture=True)
    check_exports(exported, config, clients)
    exclusive_text(journal / "exports-active.txt", exported)
    print("NFS pilot ready: v4.1, reviewed worker IPs and dedicated quota exports.", flush=True)


def prepare_nfs(bundle, plan, resume=False):
    config = json.loads((bundle / "nfs-acceptance.json").read_text())
    server, clients = nfs_addresses(config)
    addresses = json.loads(run("ip", "-j", "-4", "address", "show", capture=True))
    require(any(addr.get("local") == server for entry in addresses for addr in entry["addr_info"]),
            "reviewed NFS IP is missing on this host")
    exports_dir = Path("/etc/exports.d")
    config_dir = Path("/etc/nfs.conf.d")
    exports = exports_dir / "lab-workspace-pilot.exports"
    nfsd = config_dir / "lab-workspace-pilot.conf"
    package = bundle / plan["nfsPackage"]
    require(plan["nfsPackage"] in plan["files"], "unverified NFS package")
    fields = [run("dpkg-deb", "-f", package, key, capture=True).strip() for key in ("Package", "Architecture", "Version")]
    require(fields == ["nfs-kernel-server", "amd64", plan["nfsPackageVersion"]], "unexpected NFS package")
    require(not run("ss", "-H", "-lnt", "sport = :2049", capture=True).strip(), "NFS port already in use")
    ufw = run("ufw", "status", "numbered", capture=True)
    modes = re.findall(r"^Status: (active|inactive)$", ufw, flags=re.M)
    require(len(modes) == 1 and (resume or RULE not in ufw), "UFW state or existing pilot rules require review")
    rules_path = Path("/etc") / (RULE + ".nft")
    systemd = Path("/etc/systemd/system")
    guard_unit = systemd / GUARD_SERVICE
    dependency_dir = systemd / "nfs-server.service.d"
    dependency = dependency_dir / "lab-workspace-pilot-firewall.conf"
    rules = guard_rules(server, clients)
    configs = {
        rules_path: rules,
        guard_unit: "[Unit]\nDescription=Allow only reviewed NFS pilot clients\nBefore=nfs-server.service\n"
                    "[Service]\nType=oneshot\nRemainAfterExit=yes\n"
                    f"ExecStart=/usr/sbin/nft -f {rules_path}\n"
                    f"ExecStop=/usr/sbin/nft delete table inet {NFT_TABLE}\n",
        dependency: f"[Unit]\nBindsTo={GUARD_SERVICE}\nAfter={GUARD_SERVICE}\n",
        exports: (bundle / "lab-storage.exports").read_text(),
        nfsd: (bundle / "lab-storage-nfs.conf").read_text() + f"host={server}\nport=2049\n",
    }
    journal = Path("/var/backups/lab-storage-maintenance") / ("nfs-pilot-" + digest(bundle / "plan.json")[:12])
    args = ["/usr/bin/python3", "-E", "-s", bundle / "portal-storage.py", "prepare",
            "--config", bundle / "nfs-acceptance.json", "--helper", bundle / "quota-helper"]
    (bundle / "quota-helper").chmod(0o700)
    if resume:
        require(set(exports_dir.glob("*.exports")) == {exports} and set(config_dir.glob("*.conf")) == {nfsd},
                "unexpected active export configuration; inspect before resuming")
        default_exports = Path("/etc/exports")
        require(not default_exports.exists() or all(not line.strip() or line.lstrip().startswith("#")
                for line in default_exports.read_text().splitlines()), "unexpected exports in /etc/exports")
        require_owned(journal / "plan.json", (bundle / "plan.json").read_text())
        require_owned(journal / "ufw-after.txt", ufw)
        require_owned(journal / "firewall-active.txt", run("nft", "list", "table", "inet", NFT_TABLE, capture=True))
        for path, content in configs.items():
            require_owned(path, content)
        run("systemctl", "is-active", "--quiet", GUARD_SERVICE)
        run(*args, "--execute")
        try:
            finish_nfs(package, plan, config, server, clients, journal)
        except BaseException:
            subprocess.run(["systemctl", "disable", "--now", "nfs-server.service"], env=ENV, capture_output=True)
            raise
        return
    require(not Path("/etc/exports").exists() and not list(exports_dir.glob("*.exports"))
            and not list(config_dir.glob("*.conf")) and not Path(config["storage_root"]).exists()
            and package_state() in ("", "not-installed"),
            "existing NFS setup requires explicit review")
    require(not any(p.exists() or p.is_symlink() for p in (rules_path, guard_unit, dependency))
            and f"table inet {NFT_TABLE}" not in run("nft", "list", "tables", capture=True),
            "existing NFS firewall guard requires review")
    candidate = bundle / "firewall.nft"
    exclusive_text(candidate, rules)
    run("nft", "--check", "--file", candidate)
    commands = [["ufw", "insert", "1", "allow", "in", "from", source, "to", server, "port", "2049",
                 "proto", "tcp", "comment", RULE] for source in clients] if modes == ["active"] else []
    for command in commands:
        run(command[0], "--dry-run", *command[1:], capture=True)
    journal.mkdir(mode=0o700, parents=True)
    exclusive_text(journal / "ufw-before.txt", ufw)
    exclusive_text(journal / "plan.json", (bundle / "plan.json").read_text())
    print("NFS rollback record: " + str(journal), flush=True)

    run(*args)
    run(*args, "--execute")
    try:
        dependency_dir.mkdir(mode=0o755, exist_ok=True)
        exports_dir.mkdir(mode=0o755, exist_ok=True)
        for path, content in configs.items():
            exclusive_text(path, content)
        run("systemctl", "daemon-reload")
        run("systemctl", "start", GUARD_SERVICE)
        exclusive_text(journal / "firewall-active.txt", run("nft", "list", "table", "inet", NFT_TABLE, capture=True))
        for command in commands:
            run(*command)
        applied = run("ufw", "status", "numbered", capture=True)
        rules = [line for line in applied.splitlines() if line.startswith("[")]
        require(len(rules) >= len(commands) and all(RULE in line for line in rules[:len(commands)]),
                "expected the reviewed pilot firewall rules at the start of the UFW chain")
        exclusive_text(journal / "ufw-after.txt", applied)
        require(run("nfsconf", "--get", "nfsd", "host", capture=True).strip() == server,
                "NFS config did not select the reviewed bind address")
        finish_nfs(package, plan, config, server, clients, journal)
    except BaseException:
        subprocess.run(["systemctl", "disable", "--now", "nfs-server.service"], env=ENV, capture_output=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--resume-nfs", action="store_true")
    args = parser.parse_args()
    bundle = args.bundle.resolve()
    raw = (bundle / "plan.json").read_bytes()
    plan = json.loads(raw)
    verify(bundle, plan)
    require(run("hostname", "-s", capture=True).strip() == plan["node"], "bundle targets another node")
    require(run("uname", "-sm", capture=True).strip() == "Linux x86_64", "expected Linux amd64 target")
    if not args.execute:
        print("Host and staged bundle checksums verified.")
        return
    require(os.geteuid() == 0, "administrator execution requires root")
    root = Path("/opt/lab-storage-pilot")
    for parent in root.parents:
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
                "storage installer parent is not root protected")
    root.mkdir(mode=0o700, exist_ok=True)
    info = root.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
            "storage installer staging directory is not root protected")
    with tempfile.TemporaryDirectory(prefix="lab-nfs-pilot-", dir=root) as temporary:
        secured = Path(temporary)
        for name in plan["files"]:
            shutil.copyfile(bundle / name, secured / name)
        (secured / "plan.json").write_bytes(raw)
        verify(secured, plan)
        import_images(secured, plan["images"])
        if "nfsPackage" in plan:
            prepare_nfs(secured, plan, args.resume_nfs)
    print("COMPLETE: pilot host preparation verified.")


if __name__ == "__main__":
    main()

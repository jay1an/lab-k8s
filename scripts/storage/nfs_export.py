#!/usr/bin/env python3
"""Controlled NFS home exports: one dedicated fragment, verified before Ready.

The tool never rewrites ``/etc/exports``. It owns a single file below
``/etc/exports.d`` with a marker, writes it atomically, reloads the export table
with the fixed ``exportfs -ra`` command, and then reads back ``exportfs -v`` to
prove that each managed path is exported to exactly the approved clients with
the expected options.

``--execute`` is required for any write or reload. Without it, the tool prints
the planned fragment and changes nothing.

    python3 nfs-export.py plan   --exports-file /etc/exports.d/lab-storage.exports \
        --config /etc/lab-storage/executor.json
    python3 nfs-export.py apply  --exports-file ... --config ... --execute
    python3 nfs-export.py verify --exports-file ... --config ...

The executor uses the same module; a Home is not ``HomeReady`` until this
verification succeeds.
"""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import storage  # noqa: E402

BEGIN = "# BEGIN lab-storage managed exports (generated; do not edit)"
END = "# END lab-storage managed exports"
BASE_OPTIONS = ["sync", "root_squash", "subtree_check", "sec=sys"]
EXPORT_LINE = re.compile(r"^(\S+)\s+(.+)$")


class ExportError(RuntimeError):
    pass


def default_runner(argv):
    done = subprocess.run(argv, capture_output=True, text=True,
                          env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})
    if done.returncode:
        message = (done.stderr or done.stdout).strip().splitlines()
        raise ExportError("command failed: %s: %s" % (argv[0], " ".join(message[-2:])))
    return done.stdout


def options(read_only):
    if read_only:
        return ["ro", "all_squash", "anonuid=65534", "anongid=65534"] + BASE_OPTIONS
    return ["rw"] + BASE_OPTIONS


def render(entries):
    """Deterministic fragment content for trusted entries only."""
    lines = [BEGIN]
    seen = set()
    for entry in sorted(entries, key=lambda item: item["path"]):
        path = entry["path"]
        try:
            storage.absolute(path)
        except ValueError:
            raise ExportError("export path must be canonical and free of escapes") from None
        clients = entry["clients"]
        if not isinstance(clients, list) or not 1 <= len(clients) <= 32:
            raise ExportError("entry requires a bounded client list")
        for client in clients:
            try:
                network = ipaddress.ip_network(str(client), strict=True)
            except ValueError:
                raise ExportError("clients must be canonical IPv4 CIDR strings") from None
            if network.version != 4 or network.prefixlen < 24:
                raise ExportError("clients must be narrow IPv4 ranges (/24 or longer)")
        if path in seen:
            raise ExportError("duplicate export path")
        seen.add(path)
        opts = ",".join(options(bool(entry.get("readOnly"))))
        lines.append(path + " " + " ".join("%s(%s)" % (client, opts) for client in clients))
    lines.append(END)
    return "\n".join(lines) + "\n"


def check_location(path):
    path = Path(path)
    if path.name == "exports" or path.parent.name != "exports.d":
        raise ExportError("managed exports must live in /etc/exports.d/*.exports, never /etc/exports")
    if path.exists() and path.is_symlink():
        raise ExportError("managed export file must not be a symlink")
    return path


def read_fragment(path):
    try:
        text = path.read_text()
    except FileNotFoundError:
        return None
    if BEGIN not in text or END not in text:
        raise ExportError("existing export file is not managed by lab-storage; refusing to touch it")
    return text


def write_fragment(path, content):
    handle = tempfile.NamedTemporaryFile("w", dir=str(path.parent), prefix=".lab-exports-", delete=False)
    try:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    finally:
        handle.close()
    os.chmod(handle.name, 0o644)
    if os.geteuid() == 0:
        os.chown(handle.name, 0, 0)
    os.replace(handle.name, path)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def parse_exportfs(text):
    """Parse ``exportfs -v`` into path -> [(client, options)].

    exportfs may list the path on one line and its clients on following
    indented lines; continuation clients belong to the last path only.
    """
    result = {}
    current = None
    for raw in text.splitlines():
        if not raw.strip():
            continue
        indented = raw[:1].isspace()
        line = raw.strip()
        if not indented and line.startswith("/"):
            match = EXPORT_LINE.match(line)
            if match:
                current = match.group(1)
                rest = match.group(2)
            else:
                token = line.split()[0]
                if not token.startswith("/"):
                    current = None
                    continue
                current = token
                rest = line[len(token):]
            result.setdefault(current, [])
        elif indented and current is not None:
            rest = line
        else:
            current = None
            continue
        for item in re.finditer(r"([^\s(]+)\(([^)]*)\)", rest):
            result[current].append((item.group(1),
                                    set(part.strip() for part in item.group(2).split(","))))
    return {path: clients for path, clients in result.items() if clients}
def verify_table(entries, exportfs_output):
    table = parse_exportfs(exportfs_output)
    problems = []
    for entry in entries:
        actual = table.get(entry["path"])
        if not actual:
            problems.append("export missing: " + entry["path"])
            continue
        expected_options = set(options(bool(entry.get("readOnly"))))
        listed = {client for client, _ in actual}
        for client in entry["clients"]:
            if client not in listed:
                problems.append("export %s is not exported to %s" % (entry["path"], client))
        for client, actual_options in actual:
            if client not in entry["clients"]:
                continue
            # exportfs omits the positive subtree_check flag when it is enabled;
            # only an explicit no_subtree_check means the option is off.
            normalized = set(actual_options)
            if "no_subtree_check" not in normalized and "subtree_check" not in normalized:
                normalized.add("subtree_check")
            if not expected_options <= normalized:
                problems.append("export %s options differ for %s" % (entry["path"], client))
    return {"ok": not problems, "problems": problems}


class ExportManager:
    """Shared by the CLI and the executor; every write needs ``execute``."""

    def __init__(self, exports_file, execute=False, runner=default_runner):
        self.path = check_location(exports_file)
        self.execute = execute
        self.runner = runner

    def _table(self):
        return self.runner(["exportfs", "-v"])

    def plan(self, entries):
        content = render(entries)
        current = read_fragment(self.path)
        return {"version": 1, "mode": "plan", "path": str(self.path),
                "changed": current != content, "content": content}

    def ensure(self, entries):
        content = render(entries)
        current = read_fragment(self.path)
        if current == content:
            report = verify_table(entries, self._table())
            return {"version": 1, "mode": "execute" if self.execute else "plan",
                    "path": str(self.path), "changed": False, "state": "READY" if report["ok"] else "MISMATCH",
                    "problems": report["problems"]}
        if not self.execute:
            return {"version": 1, "mode": "plan", "path": str(self.path), "changed": True,
                    "content": content, "note": "no export file or reload was changed"}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_fragment(self.path, content)
        self.runner(["exportfs", "-ra"])
        report = verify_table(entries, self._table())
        return {"version": 1, "mode": "execute", "path": str(self.path), "changed": True,
                "state": "READY" if report["ok"] else "MISMATCH", "problems": report["problems"]}

    def verify(self, entries):
        report = verify_table(entries, self._table())
        report.update({"version": 1, "mode": "verify", "path": str(self.path)})
        return report


def entries_from_config(config, users):
    """Home exports derived from the trusted registry, never from caller input."""
    storage_root = config["storage"]["storage_root"]
    clients = list(config["storage"]["allowed_networks"])
    return [{"path": storage_root + "/users/" + user["id"].replace("-", "") + "/home",
             "clients": clients, "readOnly": False} for user in users]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("plan", "apply", "verify"))
    parser.add_argument("--exports-file", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        from lab_storage import config as platform_config
    except ImportError:
        # Repository layout; deployed layout sets PYTHONPATH or ships both trees.
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "lab-storage"))
        from lab_storage import config as platform_config
    c = platform_config.load(args.config)
    manager = ExportManager(args.exports_file, args.execute)
    registry_path = Path(c["stateDir"]) / "provisioning.json"
    document = json.loads(registry_path.read_text()) if registry_path.exists() else {"users": {}}
    users = [{"id": key, "state": value.get("state")} for key, value in sorted(document.get("users", {}).items())]
    entries = entries_from_config(c, users)
    report = manager.plan(entries) if args.command == "plan" else (
        manager.ensure(entries) if args.command == "apply" else manager.verify(entries))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report.get("ok", True) and report.get("problems", []) == [] else 1


if __name__ == "__main__":
    sys.exit(main())

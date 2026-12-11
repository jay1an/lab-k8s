#!/usr/bin/env python3
"""Legacy Caddy/DNS retirement planner and guarded switch (default: plan only).

Old exact hosts: coder-candidate.lab.internal, idp-candidate.lab.internal,
*.apps.coder-candidate.lab.internal. Keep new hosts and all unrelated sites.
"""
import argparse, json, os, pathlib, re, shutil, subprocess, sys, tempfile, time

OLD_HOSTS = ["coder-candidate.lab.internal", "idp-candidate.lab.internal",
             "*.apps.coder-candidate.lab.internal"]
NEW_HOSTS = ["coder.lab.apple1ab.site", "idp.lab.apple1ab.site", "*.apps.lab.apple1ab.site"]
CURRENT = "/etc/lab-portal"
RELEASES = "/opt/lab-portal/releases"
UNIT = "lab-portal-gateway.service"
HOSTS = "/etc/hosts"
BACKUP_ROOT = "/var/backups/lab-legacy-gateway"
MARKER_START = "# BEGIN LAB-CANDIDATE-A1"
MARKER_END = "# END LAB-CANDIDATE-A1"
EVIDENCE_KEYS = ["old_pods_clear", "template_refs_clear", "old_nfs_clear",
                 "old_backup_deps_clear", "old_proxy_clear", "new_routes_verified"]


def run(args, **kwargs):
    return subprocess.run(args, capture_output=True, text=True, check=False, **kwargs)


def load(path):
    return json.loads(pathlib.Path(path).read_text())


def host_literals(node, path=()):
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("host", "sni") and isinstance(value, list):
                for host in value:
                    if isinstance(host, str):
                        yield host, path + (key,)
            else:
                yield from host_literals(value, path + (key,))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from host_literals(value, path + (str(index),))


def old_embedded(node, path=()):
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("host", "sni"):
                continue
            found.extend(old_embedded(value, path + (key,)))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found.extend(old_embedded(value, path + (str(index),)))
    elif isinstance(node, str):
        for old in OLD_HOSTS:
            if re.search(r"(?<![a-zA-Z0-9.-])" + re.escape(old) + r"(?![a-zA-Z0-9.-])", node):
                found.append(".".join(path))
    return found


def strip_old_hosts(node):
    removed = 0
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("host", "sni") and isinstance(value, list):
                kept = [item for item in value if item not in OLD_HOSTS]
                removed += len(value) - len(kept)
                node[key] = kept
            else:
                removed += strip_old_hosts(value)
    elif isinstance(node, list):
        for value in node:
            removed += strip_old_hosts(value)
    return removed


def caddy_plan(config, cert_paths):
    hosts = {}
    for host, path in host_literals(config):
        hosts.setdefault(host, []).append(".".join(path))
    present = {host: host in hosts for host in OLD_HOSTS}
    if not all(present.values()):
        raise ValueError("not all expected old hosts are present: " + json.dumps(present))
    embedded = sorted(set(old_embedded(config)))
    if embedded:
        raise ValueError("old hosts embedded outside host/sni lists: " + ", ".join(embedded))
    new_before = {host: hosts.get(host, []) for host in NEW_HOSTS}
    if not all(new_before.values()):
        raise ValueError("new host set is incomplete")
    rendered = json.loads(json.dumps(config))
    removed = strip_old_hosts(rendered)
    remaining = [host for host, _ in host_literals(rendered)]
    if any(host in OLD_HOSTS for host in remaining):
        raise ValueError("old host remains after render")
    if not all(host in remaining for host in NEW_HOSTS):
        raise ValueError("new host disappeared from rendered config")
    other_before = {host for host in hosts if host not in OLD_HOSTS and host not in NEW_HOSTS}
    other_after = {host for host in remaining if host not in NEW_HOSTS}
    if other_after != other_before:
        raise ValueError("unrelated site set changed")
    return {"removed_hosts": removed, "old_hosts_present": present, "new_hosts": new_before,
            "other_sites": sorted(other_before), "rendered": rendered,
            "old_cert_candidates": cert_paths}


def hosts_plan(text):
    lines = text.splitlines(True)
    starts = [i for i, line in enumerate(lines) if line.strip() == MARKER_START]
    ends = [i for i, line in enumerate(lines) if line.strip() == MARKER_END]
    if len(starts) != 1 or len(ends) != 1 or ends[0] <= starts[0]:
        raise ValueError("legacy hosts marker block missing/ambiguous")
    block = "".join(lines[starts[0]:ends[0] + 1])
    if any(host in block.replace("*", "") for host in NEW_HOSTS):
        raise ValueError("new host found inside old hosts marker block")
    if not any(host in block for host in OLD_HOSTS):
        raise ValueError("marker block does not contain an old host")
    rendered = "".join(lines[:starts[0]] + lines[ends[0] + 1:])
    return {"removed_block": block, "rendered": rendered}


def evidence_ok(path):
    evidence = load(path)
    missing = [key for key in EVIDENCE_KEYS if evidence.get(key) is not True]
    if missing:
        raise ValueError("missing retirement evidence: " + ", ".join(missing))
    return evidence


def active_release():
    path = pathlib.Path(CURRENT)
    if not path.is_symlink():
        raise ValueError("active gateway is not a release symlink")
    base = path.resolve(strict=True)
    if base.parent != pathlib.Path(RELEASES) or base.stat().st_uid != 0:
        raise ValueError("unexpected active gateway release")
    return base


def backup(base, hosts_text):
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    target = pathlib.Path(BACKUP_ROOT) / ("gateway-" + stamp)
    target.mkdir(parents=True, mode=0o700)
    os.chmod(target, 0o700)
    shutil.copy2(base / "caddy.json", target / "caddy.json")
    (target / "hosts").write_text(hosts_text)
    (target / "previous_release").write_text(str(base) + "\n")
    return target


def rollback(args):
    if os.geteuid() != 0 or run(["hostname"]).stdout.strip() != "lab-control-01":
        raise SystemExit("rollback requires root on lab-control-01")
    backup = pathlib.Path(args.backup)
    caddy = backup / "caddy.json"; hosts = backup / "hosts"; previous = backup / "previous_release"
    if not (caddy.is_file() and hosts.is_file() and previous.is_file()):
        raise SystemExit("backup is incomplete")
    old = pathlib.Path(previous.read_text().strip())
    if old.parent != pathlib.Path(RELEASES) or not old.is_dir():
        raise SystemExit("backup previous release is invalid")
    current = pathlib.Path(CURRENT)
    current.unlink()
    current.symlink_to(old)
    run(["systemctl", "restart", UNIT])
    pathlib.Path(HOSTS).write_text(hosts.read_text())
    status = run(["curl", "--noproxy", "*", "-ksS", "-o", "/dev/null", "-w", "%{http_code}",
                  "--max-time", "5", "https://" + OLD_HOSTS[0] + "/"]).stdout.strip()
    if status != "200":
        raise SystemExit("old host did not recover after rollback")
    return {"restored_release": str(old), "old_status": status}


def stage(base, config, host_text):
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    dest = pathlib.Path(RELEASES) / ("lab-legacy-retire-" + stamp)
    dest.mkdir(mode=0o750)
    for child in base.iterdir():
        if child.name != "caddy.json":
            (dest / child.name).symlink_to(child)
    (dest / "caddy.json").write_text(json.dumps(config, indent=2) + "\n")
    return dest


def execute(args, config, plan, hosts_doc):
    if os.geteuid() != 0:
        raise SystemExit("--execute requires root on lab-control-01")
    if run(["hostname"]).stdout.strip() != "lab-control-01":
        raise SystemExit("wrong host")
    evidence_ok(args.evidence)
    base = active_release()
    current_hosts = pathlib.Path(HOSTS).read_text()
    if current_hosts != hosts_doc["source_text"]:
        raise SystemExit("hosts changed after plan; rerun")
    backup_dir = backup(base, current_hosts)
    dest = stage(base, plan["rendered"], hosts_doc["rendered"])
    link = pathlib.Path(tempfile.mkdtemp(dir=os.path.dirname(CURRENT), prefix=".legacy-switch-"))
    link = link / "gateway"; link.symlink_to(dest)
    try:
        link.replace(CURRENT)
        run(["systemctl", "restart", UNIT])
        # Verify old hosts no longer served and new hosts still 200.
        old = run(["curl", "--noproxy", "*", "-ksS", "-o", "/dev/null", "-w", "%{http_code}",
                   "--max-time", "5", "https://" + OLD_HOSTS[0] + "/"]).stdout.strip()
        new = run(["curl", "--noproxy", "*", "-sS", "-o", "/dev/null", "-w", "%{http_code}",
                   "--max-time", "5", "https://" + NEW_HOSTS[0] + "/"]).stdout.strip()
        if old == "200":
            raise SystemExit("old host still served after switch; rolling back")
        if new != "200":
            raise SystemExit("new host not healthy after switch; rolling back")
        pathlib.Path(HOSTS).write_text(hosts_doc["rendered"])
    except Exception:
        link.replace(CURRENT) if link.exists() else None
        run(["systemctl", "restart", UNIT])
        raise
    return {"backup": str(backup_dir), "release": str(dest), "old_status": old, "new_status": new}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "apply", "retire-cert", "rollback"))
    parser.add_argument("--caddy", default="/etc/lab-portal/caddy.json")
    parser.add_argument("--hosts", default=HOSTS)
    parser.add_argument("--evidence")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--old-cert")
    parser.add_argument("--backup")
    args = parser.parse_args()
    try:
        if args.command == "rollback":
            if not args.backup:
                raise SystemExit("rollback requires --backup")
            print(json.dumps(rollback(args), indent=1))
            return 0
        config = load(args.caddy)
        cert_paths = []
        tls = config.get("apps", {}).get("tls", {})
        for entry in tls.get("certificates", {}).get("load_files", []):
            cert_paths.append(entry.get("certificate", ""))
        plan = caddy_plan(config, cert_paths)
        source_hosts = pathlib.Path(args.hosts).read_text()
        hplan = hosts_plan(source_hosts)
        hplan["source_text"] = source_hosts
        plan.pop("rendered", None)
        if args.command == "plan":
            print(json.dumps({"caddy": plan, "hosts": {k: hplan[k] for k in ("removed_block", "rendered")},
                              "evidence_required": EVIDENCE_KEYS}, indent=1))
            return 0
        if args.command == "retire-cert":
            if not args.old_cert:
                raise SystemExit("retire-cert requires --old-cert")
            old = pathlib.Path(args.old_cert)
            if not old.is_file() or old.is_symlink():
                raise SystemExit("old certificate path is missing/symlink")
            if any(old.name == pathlib.Path(cert).name for cert in cert_paths):
                raise SystemExit("old certificate is still referenced by the Caddy plan/inventory")
            evidence = evidence_ok(args.evidence) if args.evidence else {}
            if evidence.get("cert_no_consumers") is not True:
                raise SystemExit("cert_no_consumers evidence is required before cert retirement")
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            target = pathlib.Path(BACKUP_ROOT) / ("certs-" + stamp)
            target.mkdir(parents=True, mode=0o700)
            os.chmod(target, 0o700)
            for path in (old, pathlib.Path(str(old).replace(".pem", "-key.pem"))):
                if path.is_file() and not path.is_symlink():
                    shutil.copy2(path, target / path.name)
                    os.chmod(target / path.name, 0o600)
            print(json.dumps({"backup": str(target), "certificate": str(old),
                              "note": "source retained for rollback window; delete only by approved list"}, indent=1))
            return 0
        if not args.execute:
            raise SystemExit("apply requires --execute; plan is default")
        plan["rendered"] = caddy_plan(config, cert_paths)["rendered"]
        result = execute(args, config, plan, hplan)
        print(json.dumps(result, indent=1))
        return 0
    except (ValueError, OSError) as error:
        print(json.dumps({"refused": str(error)[:300]}))
        return 2


if __name__ == "__main__":
    sys.exit(main())

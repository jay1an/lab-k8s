#!/usr/bin/env python3
"""Read-only legacy gateway/DNS/storage inventory. Run as root on each node for all fields.

No private key or Secret content is read. Failed/privileged checks remain explicit.
"""
import argparse, json, os, pathlib, re, socket, subprocess, sys

OLD_IP = "10.0.0.179"
OLD_HOSTS = ["coder-candidate.lab.internal", "idp-candidate.lab.internal",
             "*.apps.coder-candidate.lab.internal"]
OLD_MARKER = ("# BEGIN LAB-CANDIDATE-A1", "# END LAB-CANDIDATE-A1")
CURRENT = "/etc/lab-portal"


def cmd(args, timeout=10):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
        return {"status": "ok" if result.returncode == 0 else "error", "rc": result.returncode,
                "out": result.stdout.strip()[:4000], "err": result.stderr.strip()[:500]}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"status": "unavailable", "error": type(error).__name__}


def hostname():
    return socket.gethostname()


def read(path):
    try:
        return pathlib.Path(path).read_text()
    except OSError as error:
        return None


def caddy_summary(path):
    text = read(path)
    if text is None:
        return {"status": "permission_or_missing"}
    try:
        config = json.loads(text)
    except ValueError:
        return {"status": "invalid_json"}
    hosts, certs, keys = [], [], []
    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("host", "sni") and isinstance(value, list):
                    hosts.extend(x for x in value if isinstance(x, str))
                elif key in ("certificate", "key") and isinstance(value, str):
                    (certs if key == "certificate" else keys).append(value)
                else:
                    walk(value)
        elif isinstance(node, list):
            for value in node: walk(value)
    walk(config)
    return {"status": "ok", "hosts": sorted(set(hosts)), "certificates": sorted(set(certs)),
            "key_paths": sorted(set(keys))}


def hosts_block():
    text = read("/etc/hosts")
    if text is None:
        return {"status": "unavailable"}
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == OLD_MARKER[0]]
    ends = [i for i, line in enumerate(lines) if line.strip() == OLD_MARKER[1]]
    block = lines[starts[0]:ends[0] + 1] if starts and ends else []
    return {"status": "ok", "marker_present": bool(starts and ends), "block": block}


def file_hits(path, needles):
    text = read(path)
    if text is None:
        return {"status": "unavailable"}
    hits = [line for line in text.splitlines() if any(n in line for n in needles)]
    return {"status": "ok", "hits": hits}


def units():
    result = cmd(["systemctl", "list-units", "--all", "--type=service", "--no-legend", "--plain"])
    names = []
    if result["status"] == "ok":
        for line in result["out"].splitlines():
            parts = line.split()
            if parts and ("lab-" in parts[0] or "caddy" in parts[0] or "keycloak" in parts[0]):
                names.append({"unit": parts[0], "load": parts[1] if len(parts) > 1 else None,
                              "active": parts[2] if len(parts) > 2 else None,
                              "state": parts[3] if len(parts) > 3 else None})
    return {"status": result["status"], "units": names, "legacy_files": sorted(
        str(p) for p in pathlib.Path("/etc/systemd/system").glob("*lab-nas-legacy*"))}


def kube_summary():
    if not pathlib.Path(os.environ.get("KUBECONFIG", os.path.expanduser("~/.kube/config"))).exists():
        return {"status": "no_kubeconfig"}
    pv = cmd(["kubectl", "get", "pv", "-o", "json"], 20)
    old_pv = []
    if pv["status"] == "ok":
        try:
            for item in json.loads(pv["out"]).get("items", []):
                text = json.dumps(item)
                if OLD_IP in text:
                    old_pv.append(item.get("metadata", {}).get("name"))
        except ValueError:
            pass
    pods = cmd(["kubectl", "get", "pods", "-A", "-o", "json"], 20)
    old_pods = []
    if pods["status"] == "ok":
        try:
            for item in json.loads(pods["out"]).get("items", []):
                text = json.dumps(item)
                refs = [h for h in OLD_HOSTS if h in text]
                if refs:
                    old_pods.append({"namespace": item["metadata"].get("namespace"),
                                     "pod": item["metadata"].get("name"), "refs": refs})
        except (ValueError, KeyError):
            pass
    target = cmd(["kubectl", "get", "settings.longhorn.io", "backup-target", "-n", "longhorn-system", "-o", "jsonpath={.value}"], 15)
    return {"status": "ok", "pv_with_legacy_ip": old_pv, "pods_with_old_refs": old_pods,
            "longhorn_backup_target": target["out"] if target["status"] == "ok" else None,
            "pods_error": pods.get("err"), "pv_error": pv.get("err")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--caddy", default=CURRENT + "/caddy.json")
    parser.add_argument("--output")
    args = parser.parse_args()
    report = {"schema_version": 1, "host": hostname(), "uid": os.getuid(),
              "old_ip": OLD_IP, "old_hosts": OLD_HOSTS,
              "addresses": cmd(["ip", "-4", "-br", "addr"]),
              "routes": cmd(["ip", "-4", "route"]),
              "address_bound": OLD_IP in (cmd(["ip", "-4", "-br", "addr"])["out"] or ""),
              "units": units(),
              "hosts": hosts_block(),
              "fstab_old_refs": file_hits("/etc/fstab", [OLD_IP]),
              "exports_old_refs": file_hits("/etc/exports", [OLD_IP]),
              "exports_d_old_refs": file_hits("/etc/exports.d/lab-nas-legacy.exports", [OLD_IP]),
              "caddy": caddy_summary(args.caddy),
              "caddy_cert_dir": cmd(["ls", "-l", CURRENT + "/certs"]),
              "kube": kube_summary()}
    text = json.dumps(report, indent=1, sort_keys=True) + "\n"
    if args.output:
        pathlib.Path(args.output).write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

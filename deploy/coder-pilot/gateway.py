"""Stage or switch the lab HTTPS gateway to include the Coder pilot."""

import argparse
import fcntl
import hashlib
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


CURRENT = Path("/etc/lab-portal")
RELEASES = Path("/opt/lab-portal/releases")
UNIT = "lab-portal-gateway.service"
UPSTREAM_HOST = "coder.lab-coder-pilot.svc.cluster.local"
EDGE_FILES = {"ca.crt", "caddy", "caddy.json", "edge-sso.crt", "edge-sso.key", "portal.crt", "portal.key"}
CODER_FILES = ("coder.crt", "coder.key", "coder-upstream-ca.crt")


def load_plan(bundle):
    plan = json.loads((bundle / "plan.json").read_bytes())
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", plan["host"]):
        raise ValueError("expected an internal DNS name for Coder")
    if not re.fullmatch(r"[0-9a-f]{12}-[0-9a-f]{12}", plan["baseRelease"]):
        raise ValueError("expected a managed base release")
    if not re.fullmatch(r"[0-9a-f]{64}", plan["baseConfigSha256"]):
        raise ValueError("expected a reviewed gateway checksum")
    IPv4Address(plan["upstreamIP"])
    if "appZone" in plan and plan["appZone"] != "apps." + plan["host"]:
        raise ValueError("expected a dedicated application zone under the Coder hostname")
    if "previousCoderRelease" in plan and not re.fullmatch(r"coder-web-[0-9a-f]{16}", plan["previousCoderRelease"]):
        raise ValueError("expected a reviewed Coder gateway release")
    return plan


def render(base, plan, files, *, trial_port=None):
    if hashlib.sha256(base).hexdigest() != plan["baseConfigSha256"]:
        raise ValueError("live gateway differs from reviewed base configuration")
    config = json.loads(base)
    server = config["apps"]["http"]["servers"]["private"]
    address = str(IPv4Address(server["listen"][0].removesuffix(":443")))
    routes = server["routes"]
    allowed = routes[0]["match"][0]["remote_ip"]["ranges"]
    hosts = {host for route in routes for match in route.get("match", []) for host in match.get("host", [])}
    if hosts.intersection((plan["host"], address)) or routes[-1] != {"handle": [{"handler": "static_response", "status_code": 403}]}:
        raise ValueError("conflicting hostname or unexpected gateway fallback")
    proxy = {
        "handler": "reverse_proxy", "upstreams": [{"dial": f"{plan['upstreamIP']}:18443"}],
        "headers": {"request": {"delete": ["Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto"],
                               "set": {"Host": ["{http.request.hostport}"]}}},
        "transport": {"protocol": "http", "tls": {"server_name": UPSTREAM_HOST,
            "ca": {"provider": "file", "pem_files": [str(files / "coder-upstream-ca.crt")]}}},
    }
    app_zone = plan.get("appZone")
    coder_hosts = [plan["host"], address] + (["*." + app_zone] if app_zone else [])
    route = {"match": [{"host": coder_hosts, "remote_ip": {"ranges": allowed}}],
             "handle": [proxy], "terminal": True}
    certificates = config["apps"]["tls"]["certificates"]
    leaf = {"certificate": str(files / "coder.crt"), "key": str(files / "coder.key")}
    # Browsers omit SNI when using the IP URL. Existing DNS names still select their own leaf.
    server["tls_connection_policies"][0]["default_sni"] = plan["host"]
    if trial_port is not None:
        server["listen"] = [f"127.0.0.1:{trial_port}"]
        route["match"][0]["remote_ip"]["ranges"] = ["127.0.0.1/32"]
        server["routes"] = [route, routes[-1]]
        certificates["load_files"] = [leaf]
    else:
        routes.insert(-1, route)
        certificates["load_files"].append(leaf)
    return config


def run(*args):
    subprocess.run(args, check=True, timeout=60)


def replace_link(target):
    with tempfile.TemporaryDirectory(prefix=".lab-portal-switch-", dir=CURRENT.parent) as directory:
        link = Path(directory) / "link"
        link.symlink_to(target)
        link.replace(CURRENT)


def probe(config, plan, ca):
    address = config["apps"]["http"]["servers"]["private"]["listen"][0].removesuffix(":443")
    targets = [(plan["host"], "/healthz"), (address, "/healthz")]
    if "appZone" in plan:
        run("curl", "--noproxy", "*", "--silent", "--show-error", "--max-time", "8",
            "--cacert", ca, "--resolve", f"probe.{plan['appZone']}:443:{address}",
            "-o", "/dev/null", f"https://probe.{plan['appZone']}/")
    for route in config["apps"]["http"]["servers"]["private"]["routes"]:
        match = route.get("match", [{}])[0]
        if match.get("host") and match["host"][0] != plan["host"]:
            path = "/realms/lab/.well-known/openid-configuration" if "path" in match else "/healthz"
            targets.append((match["host"][0], path))
    for host, path in targets:
        run("curl", "--noproxy", "*", "--fail", "--silent", "--show-error", "--max-time", "8",
            "--cacert", ca, "--resolve", f"{host}:443:{address}", "-o", "/dev/null", f"https://{host}{path}")


def install(bundle, plan, rollback):
    base = RELEASES / plan["baseRelease"] / "gateway"
    previous = RELEASES / plan["previousCoderRelease"] if "previousCoderRelease" in plan else base
    reviewed_files = ("gateway.py", "plan.json", *CODER_FILES)
    fingerprint = hashlib.sha256(b"".join((bundle / file).read_bytes() for file in reviewed_files)).hexdigest()[:16]
    candidate = RELEASES / f"coder-web-{fingerprint}"
    live = CURRENT.resolve(strict=True)
    if not CURRENT.is_symlink() or live not in (previous, candidate):
        raise ValueError("current gateway does not belong to this reviewed switch")
    if not rollback:
        run("openssl", "verify", "-CAfile", base / "ca.crt", "-purpose", "sslserver", "-verify_hostname",
            plan["host"], bundle / "coder.crt")
        base_config = (base / "caddy.json").read_bytes()
        config = render(base_config, plan, candidate)
        address = config["apps"]["http"]["servers"]["private"]["listen"][0].removesuffix(":443")
        run("openssl", "verify", "-CAfile", base / "ca.crt", "-purpose", "sslserver", "-verify_ip", address, bundle / "coder.crt")
        if "appZone" in plan:
            run("openssl", "verify", "-CAfile", base / "ca.crt", "-purpose", "sslserver",
                "-verify_hostname", "probe." + plan["appZone"], bundle / "coder.crt")
        if not candidate.exists():
            if set(item.name for item in base.iterdir()) != EDGE_FILES:
                raise ValueError("unexpected managed gateway files or an existing staged release")
            with tempfile.TemporaryDirectory(prefix=".coder-web-", dir=RELEASES) as directory:
                staged = Path(directory) / "gateway"
                shutil.copytree(base, staged)
                for file in CODER_FILES:
                    shutil.copyfile(bundle / file, staged / file)
                (staged / "caddy.json").write_text(json.dumps(config, indent=2) + "\n")
                os.chown(staged, 0, base.stat().st_gid)
                for file in staged.iterdir():
                    os.chown(file, 0, base.stat().st_gid)
                    file.chmod(0o755 if file.name == "caddy" else 0o640)
                staged.rename(candidate)
        if json.loads((candidate / "caddy.json").read_bytes()) != config:
            raise ValueError("staged configuration does not match the reviewed switch")
        # Validate absolute candidate paths before switching the running service.
        run(candidate / "caddy", "validate", "--config", candidate / "caddy.json")
    target = previous if rollback else candidate
    if target == live:
        if not rollback:
            probe(config, plan, base / "ca.crt")
        return
    replace_link(target)
    try:
        run("systemctl", "restart", UNIT)
        if not rollback:
            probe(config, plan, base / "ca.crt")
    except (subprocess.SubprocessError, OSError, KeyboardInterrupt):
        replace_link(live)
        run("systemctl", "restart", UNIT)
        raise
    print("Coder gateway rollback complete." if rollback else "Coder and both existing HTTPS routes verified on port 443.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--trial-port", type=int)
    group.add_argument("--execute", action="store_true")
    group.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    bundle = args.bundle.resolve()
    plan = load_plan(bundle)
    if args.trial_port is not None:
        print(json.dumps(render((bundle / "base.json").read_bytes(), plan, bundle, trial_port=args.trial_port)))
        return
    if os.geteuid() != 0:
        raise PermissionError("switching the managed 443 gateway requires root")
    lock = os.open(RELEASES, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        install(bundle, plan, args.rollback)
    finally:
        os.close(lock)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""A1 live-discovered OIDC source fix. Default only checks; root terminal tool.

Only the actual control-node Calico allocation block may reach four candidate
IdP backchannel endpoints. Existing LAN/legacy routes and certificates remain.
--rollback restores the original legacy gateway and removes only the A1 hosts
block, retaining every candidate database, identity, image and volume.
"""
import argparse
import copy
import fcntl
import grp
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def add_backchannels(original, block):
    cfg = copy.deepcopy(original)
    routes = cfg["apps"]["http"]["servers"]["private"]["routes"]
    host = "idp-candidate.lab.internal"
    index = next(i for i, r in enumerate(routes) if r.get("match", [{}])[0].get("host") == [host] and r["handle"][0]["handler"] == "reverse_proxy")
    prototype = routes[index]
    prefix = "/realms/lab-candidate/protocol/openid-connect/"
    additions = []
    for method, paths in (("GET", ["/realms/lab-candidate/.well-known/openid-configuration", prefix + "certs", prefix + "userinfo"]), ("POST", [prefix + "token", prefix + "userinfo"])):
        r = copy.deepcopy(prototype)
        r["match"] = [{"host": [host], "remote_ip": {"ranges": [block]}, "method": [method], "path": paths}]
        additions.append(r)
    routes[index:index] = additions
    return cfg, additions


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle", required=True, type=Path)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--execute", action="store_true")
    g.add_argument("--rollback", action="store_true")
    a = ap.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("administrator terminal required; no password accepted here")
    b = a.bundle.resolve(strict=True)
    sys.path.insert(0, str(b / "tools"))
    from gateway_profile import render
    from host_step import replace_link, atomic_hosts, hosts_content, run
    current = Path("/etc/lab-portal")
    plan = json.loads((b / "PLAN.json").read_text())
    source = json.loads((b / "evidence/oidc-source-input.json").read_text())
    block = source["control_calico_block"]
    assert block == "172.20.242.0/26" and source["control_node"] == "lab-control-01"
    assert ipaddress.ip_address(source["observed_coder_pod_ip"]) in ipaddress.ip_network(block)
    legacy, base = Path(plan["gateway_base_release"]), Path(plan["gateway_new_release"])
    dest = base.with_name(base.name + "-oidc-source-v1")
    if current.resolve(strict=True) not in (base, dest):
        raise ValueError("current gateway does not match this A1 correction")
    expected = json.loads((b / "HOST-INPUTS.json").read_text())
    for path in (b / "tools/gateway_profile.py", b / "tools/host_step.py", b / "PLAN.json"):
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected[str(path)]
    assert hashlib.sha256((legacy / "caddy.json").read_bytes()).hexdigest() == plan["gateway_base_sha256"]
    if a.rollback:
        replace_link(legacy)
        atomic_hosts(hosts_content(Path("/etc/hosts").read_text(), False))
        run(["systemctl", "restart", plan["gateway_unit"]])
        run(["systemctl", "is-active", "--quiet", plan["gateway_unit"]])
        print("original gateway restored; all candidate data and images retained")
        return
    original = render((legacy / "caddy.json").read_bytes(), plan, base / "candidate.crt", base / "candidate.key")
    assert json.loads((base / "caddy.json").read_text()) == original
    cfg, additions = add_backchannels(original, block)
    routes = cfg["apps"]["http"]["servers"]["private"]["routes"]
    assert routes[:3] == original["apps"]["http"]["servers"]["private"]["routes"][:3]
    if not a.execute:
        print(json.dumps({"read_only": True, "source_block": block, "new_rules": additions, "legacy_unchanged": True}))
        return
    gid = grp.getgrnam("lab-portal-gateway").gr_gid
    with Path("/run/lock/lab-candidate-a1.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not dest.exists():
            with tempfile.TemporaryDirectory(prefix=".candidate-oidc-stage-", dir=base.parent) as t:
                staged = Path(t) / "gateway";staged.mkdir(mode=0o750);os.chown(staged, 0, gid)
                for p in base.iterdir():
                    if p.name != "caddy.json":
                        (staged / p.name).symlink_to(p)
                (staged / "caddy.json").write_text(json.dumps(cfg, indent=2) + "\n")
                os.chown(staged / "caddy.json", 0, gid);os.chmod(staged / "caddy.json", 0o640)
                staged.rename(dest)
        assert json.loads((dest / "caddy.json").read_text()) == cfg
        run([dest / "caddy", "validate", "--config", dest / "caddy.json"])
        previous = current.resolve(strict=True)
        try:
            replace_link(dest)
            run(["systemctl", "restart", plan["gateway_unit"]])
            run(["systemctl", "is-active", "--quiet", plan["gateway_unit"]])
            response = run(["curl", "--noproxy", "*", "--silent", "--show-error", "--fail", "--max-time", "10", "--cacert", b / "candidate-ca.crt", "https://idp-candidate.lab.internal/realms/lab-candidate/.well-known/openid-configuration"])
            assert json.loads(response.stdout)["issuer"] == "https://idp-candidate.lab.internal/realms/lab-candidate"
        except BaseException:
            replace_link(previous);run(["systemctl", "restart", plan["gateway_unit"]]);raise
    record = {"gateway_correction_completed": True, "release": str(dest), "actual_control_calico_block": block,
              "old_routes_preserved": True, "allowed_backchannel_rules": 2, "cluster_write": False,
              "config_sha256": hashlib.sha256((dest / "caddy.json").read_bytes()).hexdigest()}
    p = b / "evidence/host-oidc-source-executed.json";p.write_text(json.dumps(record, indent=2) + "\n");p.chmod(0o600)
    os.chown(p, b.stat().st_uid, b.stat().st_gid)
    print("candidate OIDC backchannel source correction complete; management paths remain denied")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        raise SystemExit("gateway correction failed (exit " + str(e.returncode) + "); old gateway retained/restored")

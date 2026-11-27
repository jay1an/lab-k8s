#!/usr/bin/env python3
"""Render narrowly-scoped Calico policies for the R26 pilot; never apply."""
import argparse, ipaddress, json, re, sys
import yaml

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
RESTRICTED = {2049, 5432, 3306, 6443, 6379, 3000}
PRIVATE = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8"]

def refuse(msg):
    print(json.dumps({"decision": "REFUSED", "reason": msg}, ensure_ascii=False))
    return 2

def ports(value, field, allow_empty=False):
    if not isinstance(value, list) or (not value and not allow_empty):
        raise ValueError(f"{field} must be a non-empty integer port list")
    out = []
    for p in value:
        if isinstance(p, bool) or not isinstance(p, int) or p < 1 or p > 65535:
            raise ValueError(f"{field} has invalid port {p!r}")
        if p in RESTRICTED:
            raise ValueError(f"{field} must not include restricted port {p}")
        if p not in out:
            out.append(p)
    return out

def owner_selector(ids):
    return "lab.example/owner-id in {" + ",".join('"%s"' % i for i in ids) + "}"

def policy(owner, owners, dev_ip, dev_ports, public_ports, stun_ports):
    selector = 'app == "coder-workspace"'
    other = owner_selector(owners)
    ingress = [
        {"action": "Allow", "protocol": "ICMP", "icmp": {"type": 8, "code": 0},
         "source": {"namespaceSelector": other, "selector": selector}},
        {"action": "Allow", "protocol": "ICMP", "icmp": {"type": 0, "code": 0},
         "source": {"namespaceSelector": other, "selector": selector}},
        {"action": "Allow", "protocol": "ICMP", "icmp": {"type": 8, "code": 0},
         "source": {"nets": [dev_ip + "/32"]}},
        {"action": "Allow", "protocol": "ICMP", "icmp": {"type": 0, "code": 0},
         "source": {"nets": [dev_ip + "/32"]}},
    ]
    # Same-owner UDP is bidirectional; existing Kubernetes policy covers TCP
    # only, so both ingress and egress must be added here.
    ingress.append({"action": "Allow", "protocol": "UDP", "source": {"selector": selector}})
    if dev_ports:
        ingress.append({"action": "Allow", "protocol": "TCP",
                        "source": {"nets": [dev_ip + "/32"]}, "destination": {"ports": dev_ports}})
        ingress.append({"action": "Allow", "protocol": "UDP",
                        "source": {"nets": [dev_ip + "/32"]}, "destination": {"ports": dev_ports}})
    egress = [
        {"action": "Allow", "protocol": "ICMP", "icmp": {"type": 8, "code": 0},
         "destination": {"namespaceSelector": other, "selector": selector}},
        {"action": "Allow", "protocol": "ICMP", "icmp": {"type": 0, "code": 0},
         "destination": {"namespaceSelector": other, "selector": selector}},
        {"action": "Allow", "protocol": "ICMP", "icmp": {"type": 8, "code": 0},
         "destination": {"nets": [dev_ip + "/32"]}},
        {"action": "Allow", "protocol": "ICMP", "icmp": {"type": 0, "code": 0},
         "destination": {"nets": [dev_ip + "/32"]}},
        # Same-owner UDP development traffic. TCP same-owner is already in the
        # existing Kubernetes policy and is intentionally not broadened here.
        {"action": "Allow", "protocol": "UDP", "destination": {"selector": selector}},
    ]
    if dev_ports:
        egress.append({"action": "Allow", "protocol": "TCP",
                       "destination": {"nets": [dev_ip + "/32"], "ports": dev_ports}})
        egress.append({"action": "Allow", "protocol": "UDP",
                       "destination": {"nets": [dev_ip + "/32"], "ports": dev_ports}})
    # Public HTTP/HTTPS/Git only; private, management and DB ranges stay excluded.
    egress.append({"action": "Allow", "protocol": "TCP",
                   "destination": {"notNets": PRIVATE, "ports": public_ports}})
    if stun_ports:
        egress.append({"action": "Allow", "protocol": "UDP",
                       "destination": {"notNets": PRIVATE, "ports": stun_ports}})
    return {
        "apiVersion": "projectcalico.org/v3",
        "kind": "NetworkPolicy",
        "metadata": {"name": "lab-r26-pilot-dev", "namespace": "coder-u-" + owner},
        "spec": {"order": 10, "selector": selector, "types": ["Ingress", "Egress"],
                 "ingress": ingress, "egress": egress},
    }

def render(cfg):
    owners = cfg.get("pilot_owners")
    if not isinstance(owners, list) or len(owners) != 2:
        raise ValueError("exactly two pilot owner UUIDs are required")
    if any(not isinstance(x, str) or not UUID.match(x) for x in owners) or len(set(owners)) != 2:
        raise ValueError("pilot owners must be two distinct real UUIDs")
    dev = cfg.get("dev_host", {})
    dev_ip = dev.get("ip")
    try:
        parsed = ipaddress.ip_address(dev_ip) if isinstance(dev_ip, str) else None
    except ValueError:
        parsed = None
    if parsed is None or parsed.version != 4 or str(parsed) != dev_ip:
        raise ValueError("dev_host.ip must be one exact canonical IPv4 address")
    dev_ports = ports(dev.get("ports", []), "dev_host.ports", allow_empty=True)
    public_ports = ports(cfg.get("public_egress_ports"), "public_egress_ports")
    stun = cfg.get("stun", {})
    stun_ports = ports(stun.get("ports", []), "stun.ports", allow_empty=True) if stun.get("enabled") else []
    if not public_ports:
        raise ValueError("empty public egress must not become all-network")
    docs = [policy(o, owners, dev_ip, dev_ports, public_ports, stun_ports) for o in owners]
    return docs

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    try:
        cfg = json.loads(open(a.config, encoding="utf-8").read())
        docs = render(cfg)
    except Exception as exc:
        return refuse(str(exc))
    text = yaml.safe_dump_all(docs, sort_keys=False)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    print(text, end="")
    return 0

if __name__ == "__main__":
    sys.exit(main())

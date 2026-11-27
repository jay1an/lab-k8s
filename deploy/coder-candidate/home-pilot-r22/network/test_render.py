#!/usr/bin/env python3
"""Offline positive/negative checks for the R26 Calico renderer."""
import copy
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import r26_network_render as R

BASE = json.loads((HERE / "r26-example.json").read_text())
OWNERS = BASE["pilot_owners"]
PRIVATE = {"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8"}

def expect_refuse(name, mutate):
    cfg = copy.deepcopy(BASE)
    mutate(cfg)
    try:
        R.render(cfg)
    except ValueError:
        return
    raise AssertionError(f"{name} was not refused")

def main():
    docs = R.render(BASE)
    assert len(docs) == 2
    namespaces = {d["metadata"]["namespace"] for d in docs}
    assert namespaces == {"coder-u-" + o for o in OWNERS}
    for doc in docs:
        spec = doc["spec"]
        assert spec["selector"] == 'app == "coder-workspace"'
        for rule in spec["ingress"]:
            if "namespaceSelector" in rule.get("source", {}):
                assert rule["protocol"] == "ICMP"
                assert OWNERS[0] in rule["source"]["namespaceSelector"] and OWNERS[1] in rule["source"]["namespaceSelector"]
                assert "all()" not in rule["source"]["namespaceSelector"]
            assert "destination" not in rule or rule["protocol"] in ("TCP", "UDP")
        public = [r for r in spec["egress"] if "notNets" in r.get("destination", {})]
        assert public, "public egress missing"
        for rule in public:
            assert set(PRIVATE).issubset(set(rule["destination"]["notNets"]))
            assert not (set(rule["destination"].get("ports", [])) & {2049, 5432, 3306, 6443, 6379, 3000})
        assert not any("namespaceSelector" in r.get("source", {}) and r.get("protocol") != "ICMP" for r in spec["ingress"])
        udp_same = [r for r in spec["ingress"] if r.get("protocol") == "UDP" and r.get("source", {}).get("selector") == 'app == "coder-workspace"']
        assert udp_same, "same-owner UDP ingress missing"
    expect_refuse("missing owners", lambda c: c.update(pilot_owners=[]))
    expect_refuse("duplicate owners", lambda c: c.update(pilot_owners=[OWNERS[0], OWNERS[0]]))
    expect_refuse("invalid owner", lambda c: c.update(pilot_owners=[OWNERS[0], "not-a-uuid"]))
    expect_refuse("bad dev ip", lambda c: c["dev_host"].update(ip="192.168.1.0/24"))
    for bad_ip in ("999.168.1.5", "192.168.1.999", "010.0.0.1", "192.168.1.05"):
        expect_refuse("bad dev ip " + bad_ip, lambda c, bad=bad_ip: c["dev_host"].update(ip=bad))
    expect_refuse("bool port", lambda c: c.update(public_egress_ports=[True]))
    expect_refuse("restricted port", lambda c: c.update(public_egress_ports=[443, 2049]))
    expect_refuse("empty public", lambda c: c.update(public_egress_ports=[]))
    stun = copy.deepcopy(BASE)
    stun["stun"] = {"enabled": True, "ports": [3478, 19302]}
    docs = R.render(stun)
    for doc in docs:
        udp = [r for r in doc["spec"]["egress"] if r["protocol"] == "UDP" and "notNets" in r.get("destination", {})]
        assert udp and set(udp[0]["destination"]["ports"]) == {3478, 19302}
    print("R26 renderer OK: two-owner ICMP, dev host, public egress, STUN config, negative refusals")

if __name__ == "__main__":
    main()

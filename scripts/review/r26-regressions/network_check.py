#!/usr/bin/env python3
"""Offline checks of the R26 network renderer; no cluster access."""
import argparse
import copy
import importlib.util
from pathlib import Path
import unittest

parser = argparse.ArgumentParser()
parser.add_argument("--source", type=Path, required=True)
args = parser.parse_args()
path = args.source.resolve() / "deploy/coder-candidate/home-pilot-r22/network/r26_network_render.py"
spec = importlib.util.spec_from_file_location("r26_network", path)
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)
BASE = {"pilot_owners": ["11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"],
        "dev_host": {"ip": "192.168.1.5", "ports": [22]}, "public_egress_ports": [80, 443]}


class Network(unittest.TestCase):
    def test_same_owner_udp_has_both_directions(self):
        for document in renderer.render(copy.deepcopy(BASE)):
            with self.subTest(namespace=document["metadata"]["namespace"]):
                policy = document["spec"]
                for direction, peer in (("ingress", "source"), ("egress", "destination")):
                    rules = [r for r in policy[direction] if r.get("protocol") == "UDP"
                             and r.get(peer, {}).get("selector") == policy["selector"]
                             and "namespaceSelector" not in r.get(peer, {})]
                    self.assertTrue(rules, f"same-owner UDP has no {direction} allow; existing policy allows TCP only")

    def test_invalid_ipv4_is_rejected(self):
        for address in ("999.168.1.5", "192.168.1.999", "192.168.001.5"):
            with self.subTest(address=address):
                config = copy.deepcopy(BASE)
                config["dev_host"]["ip"] = address
                with self.assertRaises(ValueError):
                    renderer.render(config)

    def test_boolean_port_is_not_an_integer_port(self):
        config = copy.deepcopy(BASE)
        config["public_egress_ports"] = [True]
        with self.assertRaises(ValueError):
            renderer.render(config)


unittest.main(argv=[__file__])

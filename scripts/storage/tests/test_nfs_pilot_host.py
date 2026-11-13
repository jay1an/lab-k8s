import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "prepare_nfs_pilot_host", Path(__file__).resolve().parents[1] / "prepare-nfs-pilot-host.py"
)
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)


class NfsPilotHostTests(unittest.TestCase):
    def test_only_explicit_clients_and_acceptance_configuration(self):
        config = {"purpose": "acceptance", "nfs_server": "192.0.2.1", "allowed_networks": ["192.0.2.3/32"]}
        self.assertEqual(pilot.nfs_addresses(config), ("192.0.2.1", ["192.0.2.3"]))
        for change in ({"purpose": "production"}, {"allowed_networks": ["192.0.2.0/24"]},
                       {"allowed_networks": ["192.0.2.1/32"]}):
            with self.assertRaises(ValueError):
                pilot.nfs_addresses({**config, **change})

    def test_export_verification_requires_complete_exact_protected_exports(self):
        config = {"storage_root": "/data/pilot", "users": [{"id": "11111111-1111-4111-8111-111111111111"}]}
        user = config["users"][0]["id"].replace("-", "")
        output = (f"/data/pilot/users/{user}/home 192.0.2.3(rw,root_squash) 192.0.2.4(rw,root_squash)\n"
                  "/data/pilot/public/datasets 192.0.2.3(ro,root_squash,all_squash) 192.0.2.4(ro,root_squash,all_squash)\n"
                  "/data/pilot/public/models 192.0.2.3(ro,root_squash,all_squash) 192.0.2.4(ro,root_squash,all_squash)\n")
        clients = ["192.0.2.3", "192.0.2.4"]
        pilot.check_exports(output, config, clients)
        for invalid in (output.replace("192.0.2.3", "*"), output.replace("ro,", "rw,"), output.splitlines()[0]):
            with self.assertRaises(ValueError):
                pilot.check_exports(invalid, config, clients)

    def test_firewall_limits_the_pilot_port_without_flushing_other_rules(self):
        rules = pilot.guard_rules("192.0.2.1", ["192.0.2.3", "192.0.2.4"])
        self.assertIn("table inet lab_workspace_nfs_pilot", rules)
        self.assertIn("ip daddr 192.0.2.1 ip saddr { 192.0.2.3, 192.0.2.4 } tcp dport 2049 accept", rules)
        self.assertLess(rules.index("tcp dport 2049 accept"), rules.index("tcp dport 2049 drop"))
        self.assertNotIn("flush", rules)


if __name__ == "__main__":
    unittest.main()

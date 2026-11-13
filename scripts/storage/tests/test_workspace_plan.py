"""Exercise the public offline command and the owner/quota boundary."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_storage import SCRIPTS, example, storage
from workspace_plan import OWNER, validate_names, workspace_objects


def inputs():
    config = example()
    config["users"][0]["quota_mib"] = 102400
    user = config["users"][0]
    return config, [{"user": {"id": user["id"], "uid": user["uid"], "gid": user["uid"],
        "displayName": "unused-display-name"}, "role": "user", "gpuCount": 0,
        "settings": {"disabled": False, "activeWorkspaces": 1, "cpuMillis": 2000, "memoryMib": 4096, "homeGib": 100}}]


class WorkspacePlanTests(unittest.TestCase):
    def test_command_binds_resources_to_immutable_owner_with_verification_off(self):
        config, accounts = inputs()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "output"
            (root / "storage.json").write_text(json.dumps(config))
            (root / "accounts.json").write_text(json.dumps(accounts))
            subprocess.run([sys.executable, str(SCRIPTS / "portal-storage.py"), "workspace-plan",
                "--config", str(root / "storage.json"), "--accounts", str(root / "accounts.json"),
                "--portal-namespace", "portal-test", "--datasets-claim", "public-datasets",
                "--models-claim", "public-models", "--output", str(output)],
                check=True, capture_output=True)
            read = lambda name: json.loads((output / name).read_text())
            plan = read("plan.json")
            for name, digest in plan["files"].items():
                self.assertEqual(hashlib.sha256((output / name).read_bytes()).hexdigest(), digest)
                self.assertNotIn(b"unused-display-name", (output / name).read_bytes())
            self.assertEqual(plan["applyOrder"], ["namespaces.json", "tenant-prerequisites.json", "volumes.json"])
            namespace, = read("namespaces.json")["items"]
            meta = namespace["metadata"]
            owner = config["users"][0]["id"].replace("-", "")
            self.assertEqual(meta["name"], "coder-u-11111111-1111-4111-8111-111111111111")
            self.assertEqual(meta["labels"][OWNER], "11111111-1111-4111-8111-111111111111")
            self.assertEqual(meta["labels"]["pod-security.kubernetes.io/enforce"], "restricted")
            self.assertEqual(set(meta["annotations"].values()), {"false"})
            tenant = read("tenant-prerequisites.json")["items"]
            self.assertEqual({item["metadata"]["namespace"] for item in tenant},
                             {"coder-u-11111111-1111-4111-8111-111111111111"})
            deny, quota, controller, observer = tenant
            self.assertEqual(deny["spec"], {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]})
            self.assertEqual(quota["spec"]["hard"], {"pods": "1", "requests.cpu": "2000m",
                "limits.cpu": "2000m", "requests.memory": "4096Mi", "limits.memory": "4096Mi"})
            self.assertEqual([item["subjects"][0]["name"] for item in (controller, observer)],
                ["lab-operator", "lab-portal-observer"])
            self.assertEqual({item["subjects"][0]["namespace"] for item in (controller, observer)}, {"portal-test"})
            volumes = read("volumes.json")["items"]
            for pv, pvc in zip(volumes[::2], volumes[1::2]):
                self.assertEqual(pv["spec"]["persistentVolumeReclaimPolicy"], "Retain")
                self.assertEqual(pv["spec"]["claimRef"], {"namespace": pvc["metadata"]["namespace"],
                    "name": pvc["metadata"]["name"]})
                self.assertEqual(pv["metadata"]["labels"][OWNER], config["users"][0]["id"])
                self.assertEqual(pvc["spec"]["volumeName"], pv["metadata"]["name"])
            self.assertEqual([item["metadata"]["name"] for item in volumes[1::2]],
                ["home-" + owner, "public-datasets", "public-models"])
            self.assertEqual(volumes[0]["spec"]["capacity"]["storage"], "102400Mi")
            for pv in (volumes[2], volumes[4]):
                self.assertTrue(pv["spec"]["csi"]["readOnly"])
                self.assertIn("ro", pv["spec"]["mountOptions"])

    def test_missing_disabled_duplicate_and_inconsistent_accounts_are_rejected(self):
        config, accounts = inputs()
        config = storage.config(config)
        for group, field, value in [
            ("user", "id", "22222222-2222-4222-8222-222222222222"),
            ("user", "uid", 10001),
            ("user", "gid", 10001),
            ("settings", "disabled", True),
            ("settings", "cpuMillis", 0),
            ("settings", "homeGib", 99),
        ]:
            changed = copy.deepcopy(accounts)
            changed[0][group][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                workspace_objects(config, changed, "portal-test")
        with self.assertRaises(ValueError):
            workspace_objects(config, accounts + accounts, "portal-test")
        with self.assertRaises(ValueError):
            validate_names(config, "portal-test", "home-" + config["users"][0]["id"].replace("-", ""), "models")

import json
import os
from pathlib import Path
import tempfile
import unittest

from fakes import FakeKube, FakeQuota, LocalTree, USER, USER2, platform_config

from lab_storage import config as config_module, model, provisioner
from lab_storage.kube import KubeError

def request(user=USER, task="task-0001", quota=32, username="jay1an", extra=None):
    value = {"task_id": task, "coder_user_id": user, "username": username, "quota_mib": quota}
    if extra:
        value.update(extra)
    return value


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = config_module.validate(platform_config(self.temp.name))
        self.backend, self.kube, self.tree = FakeQuota(), FakeKube(), LocalTree()
        self.service = provisioner.Provisioner(self.config, self.backend, self.tree, self.kube, sleep=lambda _: None)
        self.owner = model.id32(USER)
        self.namespace = "coder-u-" + USER
        self.home = Path(self.config["storage"]["storage_root"]) / "users" / self.owner / "home"

    def register_namespace(self, user=USER):
        self.kube.namespaces["coder-u-" + user] = user


class ProvisionTests(Base):
    def test_first_provision_publishes_identity_and_ready_binding(self):
        self.register_namespace()
        result = self.service.provision(request())
        self.assertEqual(result["state"], "READY")
        self.assertTrue(result["home"]["ready"])
        self.assertEqual((result["home"]["uid"], result["home"]["project_id"]), (10000, 100000))
        self.assertEqual(result["home"]["namespace"], self.namespace)
        self.assertEqual(result["home"]["claim"], "home-" + self.owner)
        self.assertEqual(self.backend.published, [10000])
        self.assertEqual(self.backend.quota(100000)["blocks"], 32 * 1024)
        self.assertTrue(self.home.is_dir())
        self.assertEqual(self.home.stat().st_mode & 0o777, 0o700)
        volume = self.kube.object("PersistentVolume", "lab-home-" + self.owner)
        claim = self.kube.object("PersistentVolumeClaim", "home-" + self.owner, self.namespace)
        self.assertEqual(volume["spec"]["persistentVolumeReclaimPolicy"], "Retain")
        self.assertEqual(volume["spec"]["claimRef"], {"namespace": self.namespace, "name": "home-" + self.owner})
        self.assertEqual(claim["spec"]["volumeName"], "lab-home-" + self.owner)
        self.assertEqual(claim["status"]["phase"], "Bound")

    def test_repeat_is_idempotent_and_keeps_identity(self):
        self.register_namespace()
        first = self.service.provision(request())
        creates = list(self.kube.creates)
        second = self.service.provision(request())
        self.assertEqual(first, second)
        self.assertEqual(self.kube.creates, creates)
        document = json.loads((Path(self.config["stateDir"]) / "provisioning.json").read_text())
        self.assertEqual(len(document["users"]), 1)
        self.assertEqual(document["users"][USER]["uid"], 10000)

    def test_failure_keeps_binding_and_retry_reuses_the_same_identity(self):
        self.register_namespace()
        self.kube.fail_create = {"PersistentVolumeClaim"}
        with self.assertRaises(provisioner.ProvisioningError) as caught:
            self.service.provision(request())
        self.assertIn("injected", str(caught.exception))
        self.assertEqual(self.backend.published, [10000])
        self.assertEqual(self.service.status(USER)["state"], "FAILED")
        self.kube.fail_create = set()
        retried = self.service.provision(request())
        self.assertEqual(retried["state"], "READY")
        self.assertEqual((retried["home"]["uid"], retried["home"]["project_id"]), (10000, 100000))

    def test_quota_failure_never_exposes_an_unlimited_home(self):
        self.register_namespace()
        self.backend.fail_limit = True
        with self.assertRaises(provisioner.ProvisioningError):
            self.service.provision(request())
        self.assertEqual(self.backend.published, [])
        self.assertEqual(self.kube.creates, [])
        self.assertTrue(self.home.is_dir())
        self.assertEqual(self.home.stat().st_mode & 0o777, 0o700)
        self.assertEqual(list(self.home.iterdir()), [])
        document = json.loads((Path(self.config["stateDir"]) / "provisioning.json").read_text())
        self.assertEqual(document["users"][USER]["state"], "ALLOCATED")

    def test_namespace_must_exist_and_be_owned_by_the_account(self):
        with self.assertRaises(provisioner.ProvisioningError) as caught:
            self.service.provision(request())
        self.assertIn("namespace", str(caught.exception))
        self.assertEqual(self.kube.creates, [])
        self.kube.namespaces[self.namespace] = USER2
        with self.assertRaises(provisioner.ProvisioningError):
            self.service.provision(request(task="task-0002"))
        self.assertEqual(self.kube.creates, [])

    def test_shrinking_quota_and_reused_task_key_are_rejected(self):
        self.register_namespace()
        self.service.provision(request(quota=64))
        with self.assertRaises(provisioner.Conflict):
            self.service.provision(request(task="task-0002", quota=32))
        with self.assertRaises(provisioner.Conflict):
            self.service.provision(request(task="task-0001", quota=32))
        with self.assertRaises(provisioner.Conflict):
            self.service.provision(request(task="task-0001", user=USER2))
        with self.assertRaises(provisioner.Conflict):
            self.service.provision(request(task="task-0004", quota=128))
        document = json.loads((Path(self.config["stateDir"]) / "provisioning.json").read_text())
        self.assertEqual(document["users"][USER]["quota_mib"], 64)
        self.assertEqual(self.backend.quota(100000)["blocks"], 64 * 1024)

    def test_conflicting_existing_object_is_not_adopted(self):
        self.register_namespace()
        self.kube.objects[("persistentvolume", "lab-home-" + self.owner, None)] = {
            "kind": "PersistentVolume", "metadata": {"name": "lab-home-" + self.owner,
                                                     "labels": {"app.kubernetes.io/managed-by": "lab-storage-v1",
                                                                "resources.lab.internal/user-id": self.owner}},
            "spec": {"capacity": {"storage": "1Mi"}, "claimRef": {"namespace": "other", "name": "home"}},
        }
        with self.assertRaises(provisioner.ProvisioningError):
            self.service.provision(request())

    def test_identities_are_not_reused_after_a_failed_account(self):
        self.register_namespace()
        self.kube.fail_create = {"PersistentVolumeClaim"}
        with self.assertRaises(provisioner.ProvisioningError):
            self.service.provision(request())
        self.kube.fail_create = set()
        self.kube.namespaces["coder-u-" + USER2] = USER2
        second = self.service.provision(request(user=USER2, task="task-0002"))
        self.assertEqual(second["home"]["uid"], 10001)
        self.assertEqual(second["home"]["project_id"], 100001)
        retried = self.service.provision(request(task="task-0003"))
        self.assertEqual((retried["home"]["uid"], retried["home"]["project_id"]), (10000, 100000))


class ModelTests(unittest.TestCase):
    def test_only_identity_and_quota_are_accepted(self):
        for extra in ({"uid": 10000}, {"path": "/tmp/x"}, {"namespace": "u-x"},
                      {"claim": "home-x"}, {"grant": True}, {"quota_mib": 32.0}):
            with self.subTest(extra=extra), self.assertRaises(model.RequestError):
                model.provision_request(request(extra=extra), 1)

    def test_identifiers_are_canonical_and_bounded(self):
        for field, value in (("coder_user_id", "585608CACFFB4CCDA426CEC3C4D5DD6E"),
                             ("coder_user_id", "00000000-0000-0000-0000-000000000000"),
                             ("task_id", "short"), ("task_id", "bad/../id"),
                             ("username", "../root"), ("username", "")):
            body = request()
            body[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(model.RequestError):
                model.provision_request(body, 1)

    def test_display_name_casing_is_accepted(self):
        for name in ("Jay1an", "Alice.Smith", "bob_2", "A"):
            with self.subTest(name=name):
                self.assertEqual(model.provision_request(request(username=name), 1)["username"], name)

    def test_quota_bounds(self):
        for value in (0, -1, 1048577, True):
            with self.subTest(value=value), self.assertRaises(model.RequestError):
                model.provision_request(request(quota=value), 1)


class LegacyTests(Base):
    def record(self, **overrides):
        value = {"coder_user_id": USER, "uid": 10000, "project_id": 100000, "quota_mib": 32,
                 "inode_limit": 1024, "namespace": "lab-coder-pilot-ws", "claim": "home",
                 "volume": "lab-coder-pilot-ws-home", "note": "pilot binding reviewed 2026-11-13"}
        value.update(overrides)
        return value

    def test_legacy_binding_requires_a_matching_quota_and_is_read_only(self):
        self.backend.quotas[100000] = {"blocks": 32 * 1024, "softBlocks": 32 * 1024,
                                       "inodes": 1024, "softInodes": 1024,
                                       "bytesUsed": 4096, "inodesUsed": 3}
        with self.assertRaises(ValueError):
            self.service.record_legacy(self.record(quota_mib=64))
        document = self.service.record_legacy(self.record())
        self.assertTrue(document["legacy"])
        self.assertEqual(self.service.status(USER)["home"]["claim"], "home")
        self.assertEqual(self.backend.published, [])
        self.assertEqual(self.kube.creates, [])

    def test_legacy_binding_cannot_claim_an_allocated_identity(self):
        self.register_namespace()
        self.service.provision(request())
        with self.assertRaises(ValueError):
            self.service.record_legacy(self.record())


if __name__ == "__main__":
    unittest.main()

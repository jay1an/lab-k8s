import pathlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from fakes import FakeKube, FakeQuota, LocalTree, USER, platform_config  # noqa: E402
from lab_storage import config as config_module, model, provisioner  # noqa: E402

MIB = 1024 * 1024


def provision(task="task-r14-1000", quota=32):
    return {"task_id": task, "coder_user_id": USER, "username": "jay1an", "quota_mib": quota}


def resize(task, previous, target):
    return {"task_id": task, "coder_user_id": USER, "username": "jay1an", "quota_mib": target,
            "operation": "resize", "previous_quota_bytes": previous * MIB}


class ResizeFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = config_module.validate(platform_config(self.temp.name))
        self.backend, self.kube, self.tree = FakeQuota(), FakeKube(), LocalTree()
        self.service = provisioner.Provisioner(self.config, self.backend, self.tree, self.kube,
                                               sleep=lambda _: None)
        self.owner = model.id32(USER)
        self.namespace = "coder-u-" + USER
        self.kube.namespaces[self.namespace] = USER
        self.home = Path(self.config["storage"]["storage_root"]) / "users" / self.owner / "home"
        self.first = self.service.provision(provision())

    def test_grow_keeps_identity_files_and_syncs_quota_and_claim(self):
        (self.home / "keep.txt").write_text("data")
        result = self.service.provision(resize("task-r14-1001", 32, 64))
        self.assertEqual(result["state"], "READY")
        self.assertEqual(result["home"]["quota_mib"], 64)
        self.assertEqual(result["home"]["uid"], self.first["home"]["uid"])
        self.assertEqual(result["home"]["claim"], self.first["home"]["claim"])
        self.assertEqual((self.home / "keep.txt").read_text(), "data")
        self.assertEqual(self.backend.quota(100000)["blocks"], 64 * 1024)
        claim = self.kube.object("PersistentVolumeClaim", "home-" + self.owner, self.namespace)
        self.assertEqual(claim["status"]["capacity"]["storage"], "64Mi")
        self.assertEqual(claim["spec"]["volumeName"], "lab-home-" + self.owner)

    def test_shrink_below_usage_and_attached_pods_are_rejected(self):
        self.backend.quotas[100000]["bytesUsed"] = 50 * MIB
        with self.assertRaises(provisioner.Conflict):
            self.service.provision(resize("task-r14-1002", 32, 40))
        self.backend.quotas[100000]["bytesUsed"] = 0
        self.kube.objects[("pod", "ws-1", self.namespace)] = {
            "spec": {"volumes": [{"name": "home", "persistentVolumeClaim": {"claimName": "home-" + self.owner}}]}}
        with self.assertRaises(provisioner.Conflict):
            self.service.provision(resize("task-r14-1003", 32, 40))
        self.assertEqual(self.backend.quota(100000)["blocks"], 32 * 1024)


if __name__ == "__main__":
    unittest.main()

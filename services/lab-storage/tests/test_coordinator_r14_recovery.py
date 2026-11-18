"""Resize receipts and interrupted binding maintenance, without root/live I/O."""
import tempfile
import unittest
from pathlib import Path

from fakes import FakeKube, FakeQuota, LocalTree, USER, platform_config
from lab_storage import config, kube, model, provisioner


class CoordinatorResizeRecovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        cfg = config.validate(platform_config(self.tmp.name))
        self.kube, self.quota = FakeKube(), FakeQuota()
        self.ns = model.namespace_for(USER)
        self.kube.namespaces[self.ns] = USER
        self.service = provisioner.Provisioner(cfg, self.quota, LocalTree(), self.kube, sleep=lambda _: None)
        self.service.provision({"task_id": "r14-review-create", "coder_user_id": USER,
                                "username": "qa", "quota_mib": 32})
        self.body = {"task_id": "r14-review-resize", "coder_user_id": USER, "username": "qa",
                     "quota_mib": 64, "operation": "resize", "previous_quota_bytes": 32 << 20}
        self.claim, self.volume = "home-" + model.id32(USER), "lab-home-" + model.id32(USER)
        self.marker = Path(cfg["storage"]["storage_root"]) / "users" / model.id32(USER) / "home/keep.txt"
        self.marker.write_text("retain this file")

    def test_completed_resize_can_be_replayed_after_lost_ack(self):
        first = self.service.provision(self.body)
        repeated = self.service.provision(self.body)
        self.assertEqual(repeated["state"], "READY")
        self.assertEqual(repeated["home"], first["home"])
        self.assertEqual(self.marker.read_text(), "retain this file")

    def test_resume_after_claim_create_failed_during_rebind(self):
        self.kube.fail_create.add("PersistentVolumeClaim")
        with self.assertRaises((kube.KubeError, provisioner.ProvisioningError)):
            self.service.provision(self.body)
        self.kube.fail_create.clear()
        result = self.service.provision(self.body)
        self.assertEqual(result["state"], "READY")
        self.assertEqual(result["home"]["quota_mib"], 64)
        self.assertEqual(self.marker.read_text(), "retain this file")

    def test_foreign_volume_owner_is_rejected_before_quota_or_delete(self):
        pv = self.kube.object("PersistentVolume", self.volume)
        pv["metadata"]["labels"]["lab.example/owner-id"] = "99999999-9999-4999-8999-999999999999"
        with self.assertRaises(kube.Conflict):
            self.service.provision(self.body)
        self.assertEqual(self.quota.quota(100000)["blocks"], 32 * 1024)
        self.assertEqual(self.kube.object("PersistentVolume", self.volume), pv)

    def test_non_retain_volume_is_rejected_before_quota_or_delete(self):
        pv = self.kube.object("PersistentVolume", self.volume)
        pv["spec"]["persistentVolumeReclaimPolicy"] = "Delete"
        with self.assertRaises(kube.Conflict):
            self.service.provision(self.body)
        self.assertEqual(self.quota.quota(100000)["blocks"], 32 * 1024)
        self.assertEqual(self.kube.object("PersistentVolume", self.volume), pv)

    def test_claim_bound_elsewhere_is_rejected_before_quota_or_delete(self):
        claim = self.kube.object("PersistentVolumeClaim", self.claim, self.ns)
        claim["spec"]["volumeName"] = "another-volume"
        with self.assertRaises(kube.Conflict):
            self.service.provision(self.body)
        self.assertEqual(self.quota.quota(100000)["blocks"], 32 * 1024)
        self.assertEqual(self.kube.object("PersistentVolumeClaim", self.claim, self.ns), claim)

    def test_foreign_csi_server_is_rejected_before_quota_or_delete(self):
        pv = self.kube.object("PersistentVolume", self.volume)
        pv["spec"]["csi"]["volumeAttributes"]["server"] = "192.0.2.99"
        with self.assertRaises(kube.Conflict):
            self.service.provision(self.body)
        self.assertEqual(self.quota.quota(100000)["blocks"], 32 * 1024)
        self.assertEqual(self.kube.object("PersistentVolume", self.volume), pv)

    def test_resume_after_claim_delete_with_realistic_bound_uids(self):
        claim = self.kube.object("PersistentVolumeClaim", self.claim, self.ns)
        claim["metadata"]["uid"] = "bound-claim-instance-uid"
        pv = self.kube.object("PersistentVolume", self.volume)
        pv["spec"]["claimRef"]["uid"] = "bound-claim-instance-uid"
        delete = self.kube.delete

        def interrupted_delete(kind, name, namespace=None):
            if kind == "PersistentVolume":
                raise kube.KubeError("interrupted after PVC delete, before PV delete")
            return delete(kind, name, namespace)

        self.kube.delete = interrupted_delete
        with self.assertRaises(kube.KubeError):
            self.service.provision(self.body)
        self.kube.delete = delete
        result = self.service.provision(self.body)
        self.assertEqual(result["state"], "READY")
        self.assertEqual(result["home"]["quota_mib"], 64)
        self.assertEqual(self.marker.read_text(), "retain this file")

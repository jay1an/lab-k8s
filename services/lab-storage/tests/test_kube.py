import copy
import unittest

from fakes import FakeKube

from lab_storage import kube


def quantity(value):
    return kube.quantity_bytes(value)


def volume():
    return {
        "apiVersion": "v1", "kind": "PersistentVolume",
        "metadata": {"name": "lab-home-585608cacffb4ccda426cec3c4d5dd6e",
                     "labels": {"app.kubernetes.io/managed-by": "lab-storage-v1",
                                "lab.example/owner-id": "585608ca-cffb-4ccd-a426-cec3c4d5dd6e"}},
        "spec": {
            "capacity": {"storage": "1024Mi"}, "accessModes": ["ReadWriteMany"],
            "volumeMode": "Filesystem", "storageClassName": "",
            "persistentVolumeReclaimPolicy": "Retain",
            "claimRef": {"namespace": "coder-u-585608ca-cffb-4ccd-a426-cec3c4d5dd6e",
                         "name": "home-585608cacffb4ccda426cec3c4d5dd6e"},
            "csi": {"driver": "nfs.csi.k8s.io", "volumeHandle": "server#/share#home",
                    "readOnly": False,
                    "volumeAttributes": {"server": "10.0.0.179", "share": "/share",
                                         "mountPermissions": "0"}},
        },
    }


def claim():
    return {
        "apiVersion": "v1", "kind": "PersistentVolumeClaim",
        "metadata": {"name": "home-585608cacffb4ccda426cec3c4d5dd6e", "namespace": "coder-u-585608ca-cffb-4ccd-a426-cec3c4d5dd6e",
                     "uid": "0a1b2c3d-0000-4000-8000-000000000001", "resourceVersion": "42",
                     "labels": {"app.kubernetes.io/managed-by": "lab-storage-v1",
                                "lab.example/owner-id": "585608ca-cffb-4ccd-a426-cec3c4d5dd6e"}},
        "spec": {"accessModes": ["ReadWriteMany"], "volumeMode": "Filesystem", "storageClassName": "",
                 "volumeName": "lab-home-585608cacffb4ccda426cec3c4d5dd6e",
                 "resources": {"requests": {"storage": "1Gi"}}},
        "status": {"phase": "Bound", "capacity": {"storage": "1Gi"}},
    }


class QuantityTests(unittest.TestCase):
    def test_binary_and_decimal_quantities(self):
        self.assertEqual(quantity("1Gi"), quantity("1024Mi"))
        self.assertEqual(quantity("1Gi"), 1073741824)
        self.assertEqual(quantity("100Gi"), 107374182400)
        self.assertEqual(quantity("1G"), 1000000000)
        self.assertEqual(quantity("500m"), 0)
        self.assertEqual(quantity(2048), 2048)
        for bad in ("1Xi", "", "abc", None, True):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                quantity(bad)


class VerifyTests(unittest.TestCase):
    def test_bound_objects_with_server_fields_are_accepted(self):
        desired_pv = volume()
        bound_pv = copy.deepcopy(desired_pv)
        bound_pv["spec"]["capacity"]["storage"] = "1Gi"
        bound_pv["spec"]["claimRef"].update({"uid": "0a1b2c3d-0000-4000-8000-000000000001",
                                             "resourceVersion": "77"})
        bound_pv["metadata"]["uid"] = "pv-uid"
        kube.verify_volume(bound_pv, desired_pv)
        bound_pvc = claim()
        kube.verify_volume(bound_pvc, {**claim(), "spec": {**claim()["spec"], "resources": {"requests": {"storage": "1024Mi"}}}})

    def test_identity_drift_is_refused(self):
        desired = volume()
        for change in ("owner", "capacity", "reclaim", "readOnly", "share", "claim"):
            bound = copy.deepcopy(desired)
            if change == "owner":
                bound["metadata"]["labels"]["lab.example/owner-id"] = "11111111-1111-4111-8111-111111111111"
            if change == "capacity":
                bound["spec"]["capacity"]["storage"] = "2Gi"
            if change == "reclaim":
                bound["spec"]["persistentVolumeReclaimPolicy"] = "Delete"
            if change == "readOnly":
                bound["spec"]["csi"]["readOnly"] = True
            if change == "share":
                bound["spec"]["csi"]["volumeAttributes"]["share"] = "/other"
            if change == "claim":
                bound["spec"]["claimRef"]["name"] = "other"
            with self.subTest(change=change), self.assertRaises(kube.Conflict):
                kube.verify_volume(bound, desired)

    def test_access_mode_order_is_not_a_conflict(self):
        desired = volume()
        bound = copy.deepcopy(desired)
        bound["spec"]["accessModes"] = ["ReadWriteMany"]
        desired["spec"]["accessModes"] = ["ReadWriteMany"]
        kube.verify_volume(bound, desired)


class BoundRetryTests(unittest.TestCase):
    def setUp(self):
        self.kube = FakeKube()
        self.pv, self.pvc = volume(), claim()
        self.kube.objects[("persistentvolume", self.pv["metadata"]["name"], None)] = self.pv
        self.kube.objects[("persistentvolumeclaim", self.pvc["metadata"]["name"],
                           self.pvc["metadata"]["namespace"])] = self.pvc
        self.pv["spec"]["claimRef"]["uid"] = self.pvc["metadata"]["uid"]

    def test_retry_on_bound_objects_creates_nothing(self):
        desired_pvc = {**copy.deepcopy(self.pvc), "status": {}}
        self.kube.ensure(self.pv, None)
        self.kube.ensure(desired_pvc, self.pvc["metadata"]["namespace"])
        self.assertEqual(self.kube.creates, [])

    def test_mismatched_bound_claim_uid_is_refused(self):
        self.kube.objects[("persistentvolumeclaim", self.pvc["metadata"]["name"],
                           self.pvc["metadata"]["namespace"])]["metadata"]["uid"] = "other"
        with self.assertRaises(kube.Conflict):
            self.kube.ensure(self.pv, None)

    def test_wait_accepts_equivalent_quantity_and_rejects_other_capacity(self):
        self.kube.wait_claim_bound(self.pvc["metadata"]["namespace"], self.pvc["metadata"]["name"],
                                   "1024Mi", timeout=1, sleep=lambda _: None,
                                   volume=self.pvc["spec"]["volumeName"])
        with self.assertRaises(kube.KubeError):
            self.kube.wait_claim_bound(self.pvc["metadata"]["namespace"], self.pvc["metadata"]["name"],
                                       "2Gi", timeout=0.01, sleep=lambda _: None)


if __name__ == "__main__":
    unittest.main()

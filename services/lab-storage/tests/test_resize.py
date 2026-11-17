import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from lab_storage import model  # noqa: E402
from fakes import FakeKube  # noqa: E402

USER = "11111111-1111-4111-8111-111111111111"
MIB = 1024 * 1024


class ResizeContractTests(unittest.TestCase):
    def test_parses_resize_with_previous_and_mib_aligned_target(self):
        request = model.provision_request({
            "task_id": "task-r14-0001", "coder_user_id": USER, "username": "r8-admin",
            "quota_mib": 200, "operation": "resize", "previous_quota_bytes": 100 * MIB})
        self.assertEqual((request["operation"], request["quota_mib"], request["previous_quota_mib"]),
                         ("resize", 200, 100))

    def test_provision_default_and_rejects_bad_fields(self):
        request = model.provision_request({
            "task_id": "task-r14-0002", "coder_user_id": USER, "username": "r8-admin", "quota_mib": 100})
        self.assertEqual(request["operation"], "provision")
        for body in (
            {"task_id": "task-r14-bad", "coder_user_id": USER, "username": "u", "quota_mib": 100,
             "operation": "resize"},
            {"task_id": "task-r14-bad", "coder_user_id": USER, "username": "u", "quota_mib": 100,
             "operation": "resize", "previous_quota_bytes": 100 * MIB + 1},
            {"task_id": "task-r14-bad", "coder_user_id": USER, "username": "u", "quota_mib": 100,
             "operation": "shrink"},
        ):
            with self.assertRaises(model.RequestError):
                model.provision_request(body)

    def test_pod_using_claim_is_detected(self):
        fake = FakeKube()
        fake.objects[("pod", "ws-1", "coder-u-" + USER)] = {
            "spec": {"volumes": [{"name": "home", "persistentVolumeClaim": {"claimName": "home-x"}}]}}
        self.assertEqual(fake.pods_using_claim("coder-u-" + USER, "home-x"), ["ws-1"])
        self.assertEqual(fake.pods_using_claim("coder-u-" + USER, "home-other"), [])


if __name__ == "__main__":
    unittest.main()

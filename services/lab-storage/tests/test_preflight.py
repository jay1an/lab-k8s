import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from lab_storage import cli  # noqa: E402
from fakes import FakeKube  # noqa: E402

USER = "11111111-1111-4111-8111-111111111111"
OWNER = "11111111111141118111111111111111"


def config():
    return {"kubectl": "kubectl", "kubeconfig": "/dev/null"}


class PreflightTests(unittest.TestCase):
    def test_ready_only_when_namespace_owned_and_claim_bound(self):
        fake = FakeKube()
        fake.namespaces = {"coder-u-" + USER: USER}
        fake.objects[("persistentvolumeclaim", "home-" + OWNER, "coder-u-" + USER)] = {
            "spec": {"volumeName": "lab-home-" + OWNER, "resources": {"requests": {"storage": "100Gi"}}},
            "status": {"phase": "Bound"}}
        fake.objects[("persistentvolume", "lab-home-" + OWNER, None)] = {
            "spec": {"persistentVolumeReclaimPolicy": "Retain"}}
        self.assertTrue(cli._preflight(config(), fake, [USER])[0]["ready"])

    def test_refuses_missing_or_foreign_namespace(self):
        fake = FakeKube()
        missing = cli._preflight(config(), fake, [USER])[0]
        self.assertFalse(missing["ready"])
        self.assertFalse(missing["namespaceOwnerMatches"])
        fake.namespaces = {"coder-u-" + USER: "other"}
        foreign = cli._preflight(config(), fake, [USER])[0]
        self.assertFalse(foreign["ready"])
        self.assertFalse(foreign["namespaceOwnerMatches"])

    def test_unbound_or_wrong_volume_is_not_ready(self):
        fake = FakeKube()
        fake.namespaces = {"coder-u-" + USER: USER}
        fake.objects[("persistentvolumeclaim", "home-" + OWNER, "coder-u-" + USER)] = {
            "spec": {"volumeName": "lab-home-other", "resources": {"requests": {"storage": "0"}}},
            "status": {"phase": "Pending"}}
        entry = cli._preflight(config(), fake, [USER])[0]
        self.assertFalse(entry["ready"])
        self.assertFalse(entry["claimBound"])
        self.assertFalse(entry["claimVolumeMatches"])


if __name__ == "__main__":
    unittest.main()

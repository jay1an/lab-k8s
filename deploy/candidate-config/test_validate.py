import copy
import json
import tempfile
import unittest
from pathlib import Path

import yaml

import validate_candidate as v

HERE = Path(__file__).parent


def base():
    return copy.deepcopy(yaml.safe_load((HERE / "candidate.example.yaml").read_text()))


def deployable():
    cfg = base()
    cfg["environment"] = "candidate"
    cfg["production_ready"] = True
    cfg["coder"].update(internal_url="http://coder.lab-coder-official.svc.cluster.local:3000", port=3000)
    return cfg


class CandidateConfigTests(unittest.TestCase):
    def test_review_profile_is_not_deployable(self):
        with self.assertRaises(v.Invalid):
            v.validate(base(), for_render=True)

    def test_deployable_profile_renders(self):
        cfg = deployable()
        v.validate(cfg, for_render=True)
        with tempfile.TemporaryDirectory() as d:
            files = v.render(cfg, d)
            self.assertEqual(files, ["policy.env", "summary.json", "seed.sql"])
            seed = (Path(d) / "seed.sql").read_text()
            self.assertIn("pool_templates", seed)
            env = (Path(d) / "policy.env").read_text()
            self.assertIn("LAB_POLICY_CODER_APP_HOSTNAME=*.apps.coder-candidate.lab.internal", env)
            self.assertIn("secretKeyRef:lab-policy/lab-policy-db/url", env)
            self.assertNotIn("token=", env)

    def assert_invalid(self, mutate):
        cfg = deployable()
        mutate(cfg)
        with self.assertRaises(v.Invalid):
            v.validate(cfg, for_render=True)

    def test_rejects_placeholder(self):
        self.assert_invalid(lambda c: c["coder"].__setitem__("namespace", "REPLACE_ME"))

    def test_rejects_all_zero_uuid(self):
        self.assert_invalid(lambda c: c["bootstrap_admin"].__setitem__(
            "coder_user_id", "00000000-0000-0000-0000-000000000000"))

    def test_rejects_example_uuid(self):
        self.assert_invalid(lambda c: c["bootstrap_admin"].__setitem__(
            "coder_user_id", "11111111-1111-4111-8111-111111111111"))

    def test_rejects_unverified_template(self):
        self.assert_invalid(lambda c: c["templates"].__setitem__(
            "99999999-9999-4999-8999-999999999999",
            {"name": "x", "pool": "cpu", "param_contract": "lab.cpu.memory.gpu.scratch.v1"}))

    def test_rejects_non_v4_uuid(self):
        self.assert_invalid(lambda c: c["bootstrap_admin"].__setitem__(
            "coder_user_id", "11111111-1111-1111-1111-111111111111"))

    def test_rejects_http_access_url(self):
        self.assert_invalid(lambda c: c["coder"].__setitem__("access_url", "http://coder-candidate.lab.internal:443"))

    def test_accepts_default_https_port_omitted(self):
        v.validate(deployable(), for_render=True)

    def test_rejects_nested_under_app_host(self):
        self.assert_invalid(lambda c: c["coder"].__setitem__("app_hostname", "*.apps.coder-candidate.lab.internal.example"))

    def test_accepts_nested_application_hostname(self):
        # W3/W4 share *.apps.coder-candidate.lab.internal, nested under the public host.
        v.validate(deployable(), for_render=True)

    def test_rejects_origin_mismatch(self):
        self.assert_invalid(lambda c: c["coder"].__setitem__("allowed_origins", ["https://other.lab.internal:443"]))

    def test_rejects_wildcard_origin(self):
        def mutate(c):
            c["coder"]["allowed_origins"][0] = c["coder"]["allowed_origins"][0].replace("coder-candidate", "*")
        self.assert_invalid(mutate)

    def test_rejects_fake_secret_name(self):
        self.assert_invalid(lambda c: c["policy"]["database_secret"].__setitem__("secret", "test-db"))

    def test_rejects_missing_bad_secret_ref(self):
        self.assert_invalid(lambda c: c["resources"]["token_secret"].pop("namespace"))

    def test_rejects_open_premium_pool(self):
        self.assert_invalid(lambda c: c["pools"]["gpu-premium"].__setitem__("open", True))

    def test_rejects_unknown_template_pool(self):
        self.assert_invalid(lambda c: list(c["templates"].values())[0].__setitem__("pool", "gpu-xl"))

    def test_rejects_template_without_v4_uuid(self):
        self.assert_invalid(lambda c: c["templates"].__setitem__("not-a-uuid", {
            "name": "x", "pool": "cpu", "param_contract": "lab.cpu.memory.gpu.scratch.v1"}))

    def test_rejects_literal_credential(self):
        self.assert_invalid(lambda c: c["policy"].__setitem__("csrf_secret", "A" * 40))

    def test_rejects_same_provisioner_and_policy_namespace(self):
        self.assert_invalid(lambda c: c["provisioner"].__setitem__("namespace", c["policy"]["namespace"]))


if __name__ == "__main__":
    unittest.main()

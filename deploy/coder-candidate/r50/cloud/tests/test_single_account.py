import contextlib
import io
import json
import unittest

import support
import yaml

FIXTURES = support.ROOT / "tests" / "fixtures.json"
ONE = "11111111111111111111111111111111"
RECORD = support.ROOT / "examples" / "single-record.json"
EXPECTED = support.ROOT / "examples" / "single-expected.json"
PRODUCTION = support.ROOT / "examples" / "options.production.json"
TEST_OPTIONS = support.ROOT / "examples" / "options.active.json"
DISABLED = support.ROOT / "examples" / "options.disabled.json"


class SingleAccountTest(unittest.TestCase):
    def setUp(self):
        self.work = support.temp_workspace("w4-r50-single.")
        self.addCleanup(support.cleanup, self.work)

    def write(self, name, value):
        path = self.work / name
        path.write_text(json.dumps(value))
        return path

    def test_render_verify_revoke_positive_and_no_sensitive_values(self):
        state = self.work / "state"
        plan = support.ctl.render_single(RECORD, EXPECTED, PRODUCTION, state)
        self.assertIs(plan["single_account"], True)
        self.assertEqual(plan["nextcloud"]["nextcloud_backend"], "lab-exchange-dav")
        self.assertEqual(plan["nextcloud"]["local_access"], "targeted")
        self.assertNotIn("password", json.dumps(plan))
        artifact = json.loads((state / "single-account.json").read_text())
        self.assertNotIn("password", json.dumps(artifact))
        self.assertIn("verify-single", artifact["commands"]["verify_single"])
        self.assertIn("nextcloud_external.py", artifact["commands"]["nextcloud_apply"])
        self.assertIn("revoke", artifact["commands"]["revoke"])
        self.assertEqual(artifact["expected_binding"], json.loads(EXPECTED.read_text())["binding"])
        result = support.ctl.verify_single(state, RECORD, EXPECTED)
        self.assertTrue(result["ok"], result["errors"])
        # The rendered active state must not pre-write revoked/pending data.
        self.assertNotIn("revocation", plan)
        self.assertEqual(plan["mode"], "active")
        revoked = support.ctl.revoke_state(state)
        self.assertEqual(revoked["mode"], "revoked")
        self.assertIs(revoked["single_account"], True)
        result = support.ctl.verify_single(state, RECORD, EXPECTED)
        self.assertTrue(result["ok"], result["errors"])

    def test_fixture_entry_list_of_one_is_accepted(self):
        fixture = json.loads(FIXTURES.read_text())[0]
        record = self.write("record.json", [fixture])
        state = self.work / "state"
        plan = support.ctl.render_single(record, EXPECTED, PRODUCTION, state)
        self.assertEqual(plan["mode"], "active")
        self.assertEqual(plan["binding"]["storage_id"], ONE)
        self.assertNotIn("revoked", plan)
        self.assertNotIn("pending", plan)

    def test_single_manifest_resources_match_limitrange_and_reject_bounds(self):
        state = self.work / "state"
        support.ctl.render_single(RECORD, EXPECTED, PRODUCTION, state)
        path = state / "manifests" / "deployment.yaml"
        original = path.read_text()
        dep = yaml.safe_load(original)
        resources = dep["spec"]["template"]["spec"]["containers"][0]["resources"]
        self.assertEqual(resources["requests"], {
            "cpu": "100m", "memory": "128Mi", "ephemeral-storage": "64Mi",
        })
        self.assertEqual(resources["limits"], {
            "cpu": "250m", "memory": "256Mi", "ephemeral-storage": "128Mi",
        })
        for requests, limits, needle in (
            ({"cpu": "50m", "memory": "64Mi", "ephemeral-storage": "64Mi"}, None,
             "request resources mismatch"),
            ({"cpu": "99m", "memory": "128Mi", "ephemeral-storage": "64Mi"}, None,
             "request resources mismatch"),
            ({"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "63Mi"}, None,
             "request resources mismatch"),
            (None, {"cpu": "500m", "memory": "512Mi", "ephemeral-storage": "256Mi"},
             "limit resources mismatch"),
        ):
            dep = yaml.safe_load(original)
            resources = dep["spec"]["template"]["spec"]["containers"][0]["resources"]
            if requests is not None:
                resources["requests"] = requests
            if limits is not None:
                resources["limits"] = limits
            path.write_text(yaml.safe_dump(dep, sort_keys=False))
            result = support.ctl.verify_single(state, RECORD, EXPECTED)
            self.assertFalse(result["ok"])
            self.assertTrue(any(needle in error for error in result["errors"]), result["errors"])

    def test_cli_render_single_prints_commands_without_credential(self):
        state = self.work / "state"
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            rc = support.ctl.main([
                "render-single", "--record", str(RECORD), "--expected-binding", str(EXPECTED),
                "--options", str(PRODUCTION), "--out", str(state),
            ])
        self.assertEqual(rc, 0)
        text = output.getvalue()
        self.assertIn("verify-single", text)
        self.assertIn("nextcloud_external.py", text)
        credential = json.loads((state / "nextcloud-credential.json").read_text())["password"]
        self.assertNotIn(credential, text)
        self.assertNotIn(credential, (state / "single-account.json").read_text())
        self.assertNotIn(credential, (state / "plan.json").read_text())

    def test_rejects_missing_multiple_and_revoked_records(self):
        fixture = json.loads(FIXTURES.read_text())[0]
        record = json.loads(self.write("record.json", fixture).read_text())
        cases = [
            [],
            [fixture, fixture],
            {"binding": record["binding"], "namespace": record["namespace"]},
            {**record, "mode": "revoked"},
            {**record, "revocation": {"retain_volume": True}},
            {**record, "binding": {**record["binding"], "enabled": False}},
        ]
        for value in cases:
            with self.subTest(value=str(value)[:60]):
                path = self.write("bad-record.json", value)
                with self.assertRaises(support.ctl.ConfigError):
                    support.ctl.load_single_record(path)

    def test_rejects_mixed_test_options_and_disabled_options(self):
        for path in (TEST_OPTIONS, DISABLED):
            with self.subTest(path=path.name):
                with self.assertRaises(support.ctl.ConfigError):
                    support.ctl.render_single(RECORD, EXPECTED, path, self.work / ("state-" + path.stem))
        mixed = json.loads(PRODUCTION.read_text())
        mixed["test_nextcloud_base_url"] = "https://127.0.0.1:8443"
        path = self.write("mixed.json", mixed)
        previous = support.os.environ.get("W4_EXCHANGE_TEST_MODE")
        support.os.environ["W4_EXCHANGE_TEST_MODE"] = "1"
        try:
            with self.assertRaises(support.ctl.ConfigError):
                support.ctl.render_single(RECORD, EXPECTED, path, self.work / "state-mixed")
        finally:
            if previous is None:
                support.os.environ.pop("W4_EXCHANGE_TEST_MODE", None)
            else:
                support.os.environ["W4_EXCHANGE_TEST_MODE"] = previous
        other = json.loads(PRODUCTION.read_text())
        other["image"] = "lab.local/lab-exchange-dav@sha256:" + "c" * 64
        path = self.write("other-image.json", other)
        with self.assertRaises(support.ctl.ConfigError):
            support.ctl.render_single(RECORD, EXPECTED, path, self.work / "state-other-image")

    def test_rejects_identity_volume_and_generation_drift(self):
        expected = json.loads(EXPECTED.read_text())
        cases = [
            lambda d: d["binding"].update(nc_uid="nc-2"),
            lambda d: d["binding"].update(generation=2),
            lambda d: d["exchange"].update(pvc_uid="00000000-0000-0000-0000-000000000099"),
            lambda d: d["exchange"].update(volume_handle="pvc-00000000-0000-0000-0000-000000000099"),
            lambda d: d["exchange"].update(generation=2),
            lambda d: d.update(namespace="coder-u-00000000-0000-4000-8000-000000000002"),
            lambda d: d.pop("exchange"),
        ]
        for mutate in cases:
            value = json.loads(json.dumps(expected))
            mutate(value)
            path = self.write("expected.json", value)
            with self.subTest(mutate=str(value)[:80]):
                with self.assertRaises(support.ctl.ConfigError):
                    support.ctl.render_single(RECORD, path, PRODUCTION, self.work / "state-drift")

    def test_verify_single_rejects_drifted_state(self):
        state = self.work / "state"
        support.ctl.render_single(RECORD, EXPECTED, PRODUCTION, state)
        plan_path = state / "plan.json"
        plan = json.loads(plan_path.read_text())
        plan["binding"]["nc_uid"] = "nc-2"
        plan_path.write_text(json.dumps(plan))
        self.assertFalse(support.ctl.verify_single(state, RECORD, EXPECTED)["ok"])
        plan = json.loads((state / "plan.json").read_text())
        plan["single_account"] = False
        plan_path.write_text(json.dumps(plan))
        self.assertFalse(support.ctl.verify_single(state, RECORD, EXPECTED)["ok"])

    def test_existing_double_render_still_requires_two_users(self):
        one = self.write("one.json", [json.loads(FIXTURES.read_text())[0]])
        with self.assertRaises(support.ctl.ConfigError):
            support.ctl.render_state(one, ONE, PRODUCTION, self.work / "state-double")


if __name__ == "__main__":
    unittest.main()

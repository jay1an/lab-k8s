import copy
import json
import pathlib
import unittest

import support

FIXTURES = support.ROOT / "tests" / "fixtures.json"
ONE = "11111111111111111111111111111111"
MOUNT = "我的实验文件"


def mount(plan, mount_id, user="nc-1", host=None, root=None,
          storage="OCA\\Files_External\\Storage\\DAV"):
    return {
        "mount_id": mount_id,
        "mount_point": MOUNT,
        "applicable_users": [user],
        "applicable_groups": [],
        "configuration": {
            "host": host if host is not None else plan["nextcloud"]["host"],
            "root": root if root is not None else plan["nextcloud"]["root"],
            "secure": "true",
        },
        "authentication_type": "password::password",
        "storage": storage,
    }


class FakeAdapters:
    def __init__(self, plan, mounts):
        self.plan = plan
        self.mounts = mounts
        self.secret_auth = None
        self.secret_identity_override = None
        self.confirm_not_ready = 0
        self.confirm_timeouts = 0
        self.replica_not_ready = 0
        self.ready_replicas = 1
        self.desired_replicas = 1
        self.old_statuses = [401]
        self.rebuild_after_delete = None
        self.account_disabled = False
        self.old_session_statuses = [401]
        self.other_session_status = 200
        self.disable_calls = []
        self.config = {"full_account": False}
        self.events = []
        self.deleted_before_confirmed = False
        self.retired = False
        self.retire_calls = []
        self.retired_evidence = None
        self.retire_receipt_lost = 0
        self.delete_receipt_lost = 0

    def publish_disabled(self, auth, *, timeout):
        self.events.append("publish")
        self.secret_auth = copy.deepcopy(auth)

    def confirm_disabled(self, expected_auth, old_credential, *, timeout):
        self.events.append("confirm")
        if self.confirm_timeouts > 0:
            self.confirm_timeouts -= 1
            raise TimeoutError("projected auth still old")
        if self.replica_not_ready > 0:
            self.replica_not_ready -= 1
            return {
                "secret_auth": copy.deepcopy(self.secret_auth),
                "desired_replicas": self.desired_replicas,
                "ready_replicas": 0,
                "old_credential_statuses": [],
            }
        if self.confirm_not_ready > 0:
            self.confirm_not_ready -= 1
            statuses = [200]
            ready = self.ready_replicas
        else:
            statuses = list(self.old_statuses)
            ready = self.ready_replicas
        secret = copy.deepcopy(self.secret_auth)
        if self.secret_identity_override is not None and secret is not None:
            secret.update(self.secret_identity_override)
        if (secret == expected_auth and self.confirm_not_ready == 0
                and self.confirm_timeouts == 0
                and statuses == [401]
                and self.ready_replicas == self.desired_replicas
                and self.desired_replicas > 0):
            self.events.append("confirm_ok")
        return {
            "secret_auth": secret,
            "desired_replicas": self.desired_replicas,
            "ready_replicas": ready,
            "old_credential_statuses": statuses,
        }

    def list_mounts(self, *, timeout):
        self.events.append("list")
        return copy.deepcopy(self.mounts)

    def delete_mount(self, mount_id, *, timeout):
        self.events.append("delete")
        if "confirm_ok" not in self.events:
            self.deleted_before_confirmed = True
        self.mounts = [m for m in self.mounts if str(m["mount_id"]) != str(mount_id)]
        if self.delete_receipt_lost:
            self.delete_receipt_lost -= 1
            raise TimeoutError("delete receipt lost")
        if self.rebuild_after_delete is not None:
            self.mounts.append(copy.deepcopy(self.rebuild_after_delete))

    def disable_account(self, user, *, timeout):
        self.events.append("disable_account")
        self.disable_calls.append(user)
        if self.config.get("disable_fails"):
            raise TimeoutError("account disable timed out")
        self.account_disabled = True

    def confirm_account_disabled(self, user, *, timeout):
        self.events.append("confirm_account")
        if not self.account_disabled:
            return None
        return {
            "disabled": True,
            "old_session_statuses": list(self.old_session_statuses),
            "other_session_status": self.other_session_status,
        }

    def retire_dav(self, grant, *, timeout):
        self.events.append("retire")
        self.retire_calls.append(grant)
        self.retired = True

    def confirm_dav_retired(self, grant, *, timeout):
        self.events.append("confirm_retire")
        if self.retire_receipt_lost > 0:
            self.retire_receipt_lost -= 1
            return None
        if self.retired_evidence is not None:
            return copy.deepcopy(self.retired_evidence)
        if not self.retired:
            return None
        return {
            "deployment_present": False,
            "service_present": False,
            "auth_secret_present": False,
            "pods_holding_claim": 0,
        }


class ExchangeRevokeTest(unittest.TestCase):
    def setUp(self):
        self.work = support.temp_workspace("w4-r50-revoke.")
        self.addCleanup(support.cleanup, self.work)
        self.state = support.make_state(self.work, FIXTURES, ONE)
        self.plan = json.loads((self.state / "plan.json").read_text())
        self.other = mount(self.plan, 42, "nc-2")
        self.adapters = FakeAdapters(self.plan, [mount(self.plan, 41), copy.deepcopy(self.other)])

    def run_revoke(self, **kw):
        opts = {"timeout": 0.5, "poll": 0.01, "delays": (0,), "sleep": lambda _: None}
        opts.update(kw)
        return support.revoke.revoke(
            self.state, 1, 41, self.adapters, support.ctl, **opts
        )

    def test_complete_exchange_only_checks_secret_before_mount_and_keeps_other_user(self):
        self.adapters.confirm_not_ready = 2
        self.adapters.replica_not_ready = 1
        job = self.run_revoke()
        self.assertEqual(job["phase"], "complete")
        self.assertIn("auth_disabled", job["confirmed"])
        self.assertIn("mount_removed", job["confirmed"])
        self.assertIn("dav_retired", job["confirmed"])
        self.assertEqual(self.adapters.disable_calls, [])
        self.assertFalse(self.adapters.deleted_before_confirmed)
        self.assertLess(self.adapters.events.index("confirm_ok"), self.adapters.events.index("delete"))
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [42])
        self.assertEqual(self.adapters.retire_calls[0]["nc_uid"], "nc-1")
        self.assertFalse((self.state / "nextcloud-credential.json").exists())
        self.assertEqual(json.loads((self.state / "plan.json").read_text())["mode"], "revoked")
        self.assertEqual(json.loads((self.state / "plan.json").read_text())["generation"], 2)
        self.assertTrue((self.state / "snapshots" / "generation-1" / "nextcloud-credential.json").exists())

    def test_timeout_retry_attention_then_same_grant_resume(self):
        self.adapters.confirm_not_ready = 100000
        with self.assertRaises(support.revoke.RevokeIncomplete):
            self.run_revoke(timeout=0.02)
        job = json.loads((self.state / "exchange-revoke-1.json").read_text())
        self.assertEqual(job["phase"], "attention")
        self.assertEqual(job["pending_step"], "auth_disable")
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [41, 42])
        self.assertNotIn("delete", self.adapters.events)
        self.assertNotIn("retire", self.adapters.events)
        plan = json.loads((self.state / "plan.json").read_text())
        self.assertEqual((plan["mode"], plan["enabled"], plan["generation"]), ("revoked", False, 2))
        self.adapters.confirm_not_ready = 0
        job = self.run_revoke(timeout=1.0)
        self.assertEqual(job["phase"], "complete")
        self.assertGreaterEqual(job["attempts"], 2)
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [42])

    def test_old_journal_without_backend_field_resumes_same_grant(self):
        self.adapters.confirm_not_ready = 100000
        with self.assertRaises(support.revoke.RevokeIncomplete):
            self.run_revoke(timeout=0.02)
        journal = self.state / "exchange-revoke-1.json"
        job = json.loads(journal.read_text())
        job["grant"].pop("backend")
        journal.write_text(json.dumps(job))
        self.adapters.confirm_not_ready = 0
        self.adapters.events.clear()
        resumed = self.run_revoke(timeout=1.0)
        self.assertEqual(resumed["phase"], "complete")
        self.assertEqual(resumed["grant"]["backend"], "dav")
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [42])

    def test_same_name_rebuild_is_not_deleted_by_old_grant(self):
        rebuilt = mount(self.plan, 43)
        self.adapters.rebuild_after_delete = rebuilt
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke()
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [42, 43])
        self.assertNotIn("retire", self.adapters.events)
        job = json.loads((self.state / "exchange-revoke-1.json").read_text())
        self.assertEqual(job["phase"], "conflict")
        self.assertNotIn("retire", job["confirmed"])

    def test_stale_generation_does_not_touch_reauthorization(self):
        # Create an attention job for generation 1, then explicitly reauthorize
        # at generation 2 and try to resume the old grant.
        self.adapters.confirm_not_ready = 100000
        with self.assertRaises(support.revoke.RevokeIncomplete):
            self.run_revoke(timeout=0.02)
        support.ctl.rollback_state(self.state, 1)
        support.ctl.rotate_state(self.state)
        self.adapters.events.clear()
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke()
        self.assertEqual(self.adapters.events, [])
        plan = json.loads((self.state / "plan.json").read_text())
        self.assertEqual((plan["mode"], plan["enabled"], plan["generation"]), ("active", True, 2))
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [41, 42])

    def test_changed_volume_or_pvc_uid_is_a_conflict(self):
        self.adapters.confirm_not_ready = 100000
        with self.assertRaises(support.revoke.RevokeIncomplete):
            self.run_revoke(timeout=0.02)
        plan = json.loads((self.state / "plan.json").read_text())
        plan["exchange"]["pvc_uid"] = "00000000-0000-0000-0000-000000000099"
        (self.state / "plan.json").write_text(json.dumps(plan))
        self.adapters.events.clear()
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke()
        self.assertEqual(self.adapters.events, [])

    def test_wrong_secret_identity_is_a_conflict(self):
        self.adapters.secret_identity_override = {"nc_uid": "nc-2"}
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke()
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [41, 42])
        self.assertNotIn("delete", self.adapters.events)
        job = json.loads((self.state / "exchange-revoke-1.json").read_text())
        self.assertEqual(job["phase"], "conflict")

    def test_adapter_timeout_retries_without_unmounting(self):
        self.adapters.confirm_timeouts = 1
        job = self.run_revoke()
        self.assertEqual(job["phase"], "complete")
        self.assertGreaterEqual(job["attempts"], 2)
        self.assertFalse(self.adapters.deleted_before_confirmed)
        self.assertLess(self.adapters.events.index("confirm_ok"), self.adapters.events.index("delete"))

    def test_full_account_disable_only_on_explicit_flag_and_checks_old_sessions(self):
        self.adapters.config["full_account"] = True
        job = self.run_revoke(full_account=True)
        self.assertEqual(job["phase"], "complete")
        self.assertEqual(self.adapters.disable_calls, ["nc-1"])
        self.assertIn("account_disabled", job["confirmed"])
        self.assertIn("confirm_account", self.adapters.events)
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [42])

    def test_control_user_affected_by_account_disable_is_a_conflict(self):
        self.adapters.other_session_status = 401
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke(full_account=True)
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [41, 42])
        self.assertNotIn("delete", self.adapters.events)

    def test_dav_retirement_timeout_keeps_mount_evidence_and_attention(self):
        self.adapters.retired_evidence = {
            "deployment_present": True,
            "service_present": True,
            "auth_secret_present": True,
            "pods_holding_claim": 1,
        }
        with self.assertRaises(support.revoke.RevokeIncomplete):
            self.run_revoke(timeout=0.02)
        job = json.loads((self.state / "exchange-revoke-1.json").read_text())
        self.assertEqual(job["phase"], "attention")
        self.assertEqual(job["pending_step"], "dav_retire")
        self.assertIn("mount_removed", job["confirmed"])
        self.assertNotIn("dav_retired", job["confirmed"])
        self.assertFalse((self.state / "nextcloud-credential.json").exists())

    def test_repeat_complete_is_idempotent_with_same_grant(self):
        self.run_revoke()
        self.adapters.events.clear()
        job = self.run_revoke()
        self.assertEqual(job["phase"], "complete")
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [42])
        self.assertNotIn("delete", self.adapters.events)

    def test_optional_final_purge_removes_old_snapshot_credentials(self):
        job = self.run_revoke(purge_old_credentials=True)
        self.assertEqual(job["phase"], "complete")
        self.assertFalse((self.state / "nextcloud-credential.json").exists())
        self.assertFalse((self.state / "snapshots" / "generation-1" / "nextcloud-credential.json").exists())
        self.assertFalse((self.state / "snapshots" / "generation-1" / "auth.json").exists())
        self.assertGreaterEqual(job.get("credential_snapshots_purged", 0), 2)

    def test_purged_complete_replay_is_idempotent_without_old_key(self):
        self.run_revoke(purge_old_credentials=True)
        self.adapters.events.clear()
        job = self.run_revoke(purge_old_credentials=True)
        self.assertEqual(job["phase"], "complete")
        self.assertEqual(len(self.adapters.retire_calls), 1)
        self.assertNotIn("publish", self.adapters.events)
        self.assertNotIn("delete", self.adapters.events)
        self.assertNotIn("retire", self.adapters.events)

    def test_incomplete_retired_job_finishes_after_purge_without_old_key(self):
        self.run_revoke(purge_old_credentials=True)
        journal = self.state / "exchange-revoke-1.json"
        job = json.loads(journal.read_text())
        job["phase"] = "pending"
        job["pending_step"] = "credential_cleanup"
        journal.write_text(json.dumps(job))
        self.adapters.events.clear()
        resumed = self.run_revoke(purge_old_credentials=True)
        self.assertEqual(resumed["phase"], "complete")
        self.assertEqual(len(self.adapters.retire_calls), 1)
        self.assertNotIn("publish", self.adapters.events)
        self.assertNotIn("delete", self.adapters.events)
        self.assertNotIn("retire", self.adapters.events)

    def test_lost_retirement_receipt_resumes_from_current_state(self):
        self.adapters.retire_receipt_lost = 100000
        with self.assertRaises(support.revoke.RevokeIncomplete):
            self.run_revoke(timeout=0.02, delays=())
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [42])
        self.assertEqual(len(self.adapters.retire_calls), 1)
        self.adapters.retire_receipt_lost = 0
        self.adapters.events.clear()
        job = self.run_revoke()
        self.assertEqual(job["phase"], "complete")
        self.assertEqual(len(self.adapters.retire_calls), 1)
        self.assertNotIn("publish", self.adapters.events)
        self.assertNotIn("delete", self.adapters.events)
        self.assertNotIn("retire", self.adapters.events)

    def test_replaced_mount_after_complete_is_a_conflict_not_deleted(self):
        self.run_revoke()
        self.adapters.mounts.append(mount(self.plan, 43))
        self.adapters.events.clear()
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke()
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [42, 43])
        self.assertNotIn("delete", self.adapters.events)
        self.assertNotIn("retire", self.adapters.events)

    def test_unknown_retired_evidence_is_not_confirmed(self):
        self.assertFalse(support.revoke._retired_evidence({
            "deployment_present": None,
            "service_present": None,
            "auth_secret_present": None,
            "pods_holding_claim": 0,
        }))
        self.assertFalse(support.revoke._retired_evidence({
            "deployment_present": False,
            "service_present": False,
            "auth_secret_present": False,
            "pods_holding_claim": False,
        }))
        self.assertFalse(support.revoke._retired_evidence({
            "deployment_present": False,
            "service_present": False,
            "auth_secret_present": False,
            "pods_holding_claim": 0,
            "unknown": True,
        }))

    def test_unknown_or_boolean_evidence_is_not_confirmed(self):
        self.assertIsNone(support.revoke._check_account_evidence({
            "disabled": 1, "old_session_statuses": [401],
        }))
        self.assertIsNone(support.revoke._check_account_evidence({
            "disabled": True, "old_session_statuses": [True],
        }))
        self.assertIsNone(support.revoke._check_account_evidence({
            "disabled": True, "old_session_statuses": [401], "unknown": True,
        }))

    def test_completed_event_does_not_touch_reauthorization(self):
        self.run_revoke()
        support.ctl.rollback_state(self.state, 1)
        support.ctl.rotate_state(self.state)
        self.adapters.events.clear()
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke()
        self.assertEqual(self.adapters.events, [])
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [42])

    def test_purged_incomplete_with_live_dav_requires_proof(self):
        self.run_revoke(purge_old_credentials=True)
        journal = self.state / "exchange-revoke-1.json"
        job = json.loads(journal.read_text())
        job["phase"] = "pending"
        journal.write_text(json.dumps(job))
        self.adapters.retired = False
        self.adapters.events.clear()
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke(purge_old_credentials=True)
        self.assertNotIn("publish", self.adapters.events)
        self.assertNotIn("delete", self.adapters.events)
        self.assertNotIn("retire", self.adapters.events)


class SingleExchangeRevokeTest(unittest.TestCase):
    def setUp(self):
        self.work = support.temp_workspace("w4-r50-single-revoke.")
        self.addCleanup(support.cleanup, self.work)
        self.state = support.make_single_state(self.work)
        self.plan = json.loads((self.state / "plan.json").read_text())
        self.mount = mount(
            self.plan, 41, storage="OCA\\LabExchangeDav\\Storage\\ExchangeDAV",
        )
        self.adapters = FakeAdapters(self.plan, [copy.deepcopy(self.mount)])
        self.binding = support.nc.mount_binding.build(
            self.state, self.plan, copy.deepcopy(self.mount),
        )
        support.nc.mount_binding.write(self.state, self.binding)

    def run_revoke(self, **kw):
        opts = {"timeout": 0.5, "poll": 0.01, "delays": (0,), "sleep": lambda _: None}
        opts.update(kw)
        return support.revoke.revoke(
            self.state, 1, 41, self.adapters, support.ctl, **opts
        )

    def test_single_binding_positive_and_completed_replay(self):
        job = self.run_revoke()
        self.assertEqual(job["phase"], "complete")
        self.assertEqual(self.adapters.mounts, [])
        self.assertEqual(self.adapters.retire_calls[0]["backend"], "lab-exchange-dav")
        self.adapters.events.clear()
        replay = self.run_revoke()
        self.assertEqual(replay["phase"], "complete")
        self.assertNotIn("publish", self.adapters.events)
        self.assertNotIn("delete", self.adapters.events)
        self.assertNotIn("retire", self.adapters.events)

    def test_single_missing_binding_blocks_before_adapters(self):
        (self.state / "nextcloud-mount.json").unlink()
        self.adapters.events.clear()
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke()
        self.assertEqual(self.adapters.events, [])
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [41])

    def test_single_ordinary_dav_same_id_is_a_conflict(self):
        self.adapters.mounts[0]["storage"] = "OCA\\Files_External\\Storage\\DAV"
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke()
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [41])
        self.assertNotIn("delete", self.adapters.events)

    def test_single_same_name_new_id_is_a_conflict(self):
        self.adapters.mounts[0]["mount_id"] = 43
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke()
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [43])
        self.assertNotIn("delete", self.adapters.events)

    def test_single_duplicate_target_mount_is_a_conflict(self):
        self.adapters.mounts.append(copy.deepcopy(self.adapters.mounts[0]))
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke()
        self.assertEqual(len(self.adapters.mounts), 2)
        self.assertNotIn("delete", self.adapters.events)

    def test_single_changed_user_group_is_a_conflict(self):
        self.adapters.mounts[0]["applicable_groups"] = ["lab-students"]
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke()
        self.assertEqual(len(self.adapters.mounts), 1)
        self.assertNotIn("delete", self.adapters.events)

    def test_single_wrong_auth_or_secure_is_a_conflict(self):
        original = copy.deepcopy(self.adapters.mounts[0])
        for mutate in (
            lambda m: m.update(authentication_type="none::none"),
            lambda m: m["configuration"].update(secure="false"),
        ):
            with self.subTest(mutation=str(mutate)):
                self.adapters.mounts[0] = copy.deepcopy(original)
                mutate(self.adapters.mounts[0])
                self.adapters.events.clear()
                with self.assertRaises(support.revoke.Conflict):
                    self.run_revoke()
                self.assertNotIn("delete", self.adapters.events)

    def test_single_new_authorization_blocks_old_grant(self):
        support.ctl.revoke_state(self.state)
        support.ctl.rollback_state(self.state, 1)
        support.ctl.rotate_state(self.state)
        self.adapters.events.clear()
        with self.assertRaises(support.revoke.Conflict):
            self.run_revoke()
        self.assertEqual(self.adapters.events, [])
        self.assertEqual([m["mount_id"] for m in self.adapters.mounts], [41])

    def test_single_lost_delete_receipt_retries_idempotently(self):
        self.adapters.delete_receipt_lost = 1
        job = self.run_revoke()
        self.assertEqual(job["phase"], "complete")
        self.assertEqual(self.adapters.mounts, [])
        self.assertEqual(self.adapters.events.count("delete"), 1)
        self.assertEqual(len(self.adapters.retire_calls), 1)
        self.assertNotIn("conflict", [job["phase"]])


if __name__ == "__main__":
    unittest.main()

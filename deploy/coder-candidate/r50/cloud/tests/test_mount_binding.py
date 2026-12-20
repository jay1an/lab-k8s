import copy
import json
import unittest
import urllib.parse

import support

SCOPED = "OCA\\LabExchangeDav\\Storage\\ExchangeDAV"
NORMAL = "OCA\\Files_External\\Storage\\DAV"


class FakeOcc:
    """Small synthetic OCC surface for mount-binding removal tests."""

    def __init__(self):
        self.mounts = []
        self.scopes = []
        self.writes = []
        self.create_receipt_lost = False
        self.delete_receipt_lost = False
        self.next_id = 100

    def _scope(self, user, host, root):
        parsed = urllib.parse.urlsplit(host)
        return {
            "owner": user, "user": user,
            "host": parsed.netloc + parsed.path,
            "root": "/" + root.strip("/") + "/",
        }

    def __call__(self, args):
        command = args[0]
        if command == "files_external:list":
            return type("R", (), {"stdout": json.dumps(self.mounts), "stderr": ""})()
        if command == "lab_exchange_dav:list":
            return type("R", (), {"stdout": json.dumps(self.scopes), "stderr": ""})()
        if command == "files_external:create":
            name, backend, auth = args[1], args[2], args[3]
            user = None
            config = {}
            for index, value in enumerate(args):
                if value.startswith("--applicable-user="):
                    user = value.split("=", 1)[1]
                if value == "--config":
                    key, val = args[index + 1].split("=", 1)
                    config[key] = val
            self.next_id += 1
            self.mounts.append({
                "mount_id": self.next_id, "mount_point": name,
                "applicable_users": [user], "applicable_groups": [],
                "authentication_type": auth,
                "storage": SCOPED if backend == "lab-exchange-dav" else NORMAL,
                "configuration": config, "options": {},
            })
            self.writes.append(command)
            if self.create_receipt_lost:
                raise RuntimeError("lost create receipt")
            return type("R", (), {"stdout": "", "stderr": ""})()
        if command == "files_external:option":
            mount = next(m for m in self.mounts if str(m["mount_id"]) == str(args[1]))
            mount.setdefault("options", {})[args[2]] = args[3]
            self.writes.append(command)
            return type("R", (), {"stdout": "", "stderr": ""})()
        if command == "files:scan":
            return type("R", (), {"stdout": "", "stderr": ""})()
        if command == "files_external:delete":
            self.mounts = [m for m in self.mounts if str(m["mount_id"]) != str(args[1])]
            self.writes.append(command)
            if self.delete_receipt_lost:
                self.delete_receipt_lost = False
                raise RuntimeError("lost delete receipt")
            return type("R", (), {"stdout": "", "stderr": ""})()
        if command == "lab_exchange_dav:allow":
            values = dict(item.split("=", 1) for item in args[1:])
            entry = self._scope(values["--user"], values["--host-url"], values["--root"])
            if entry not in self.scopes:
                self.scopes.append(entry)
            self.writes.append(command)
            return type("R", (), {"stdout": "", "stderr": ""})()
        if command == "lab_exchange_dav:revoke":
            values = dict(item.split("=", 1) for item in args[1:])
            entry = self._scope(values["--user"], values["--host-url"], values["--root"])
            self.scopes = [scope for scope in self.scopes if scope != entry]
            self.writes.append(command)
            return type("R", (), {"stdout": "", "stderr": ""})()
        raise AssertionError("unexpected OCC command " + repr(args))


class MountBindingRemovalTest(unittest.TestCase):
    def setUp(self):
        self.work = support.temp_workspace("w4-r50-binding.")
        self.addCleanup(support.cleanup, self.work)
        self.state = support.make_single_state(self.work)
        self.occ = FakeOcc()
        self.applied = support.nc.apply_mount(self.occ, self.state)
        self.occ.writes.clear()

    def binding(self):
        return json.loads((self.state / "nextcloud-mount.json").read_text())

    def test_apply_records_trusted_binding_and_remove_is_idempotent(self):
        binding = self.binding()
        self.assertEqual(binding["mount_id"], self.applied["mount_id"])
        self.assertEqual(binding["backend"], "lab-exchange-dav")
        self.assertEqual(binding["storage"], SCOPED)
        self.assertEqual(binding["plan_generation"], 1)
        self.assertEqual(binding["binding_generation"], 1)
        self.assertIs(binding["single_account"], True)
        self.assertIn("single_artifact_sha256", binding)
        credential = json.loads((self.state / "nextcloud-credential.json").read_text())["password"]
        self.assertNotIn(credential, (self.state / "nextcloud-mount.json").read_text())
        self.assertEqual(len(self.occ.scopes), 1)
        removed = support.nc.remove_mount(self.occ, self.state)
        self.assertTrue(removed["removed"])
        self.assertTrue(removed["scope_revoked"])
        self.assertEqual(self.occ.mounts, [])
        self.assertEqual(self.occ.scopes, [])
        self.assertEqual(self.occ.writes, ["files_external:delete", "lab_exchange_dav:revoke"])
        self.occ.writes.clear()
        replay = support.nc.remove_mount(self.occ, self.state)
        self.assertFalse(replay["removed"])
        self.assertFalse(replay["scope_revoked"])
        self.assertEqual(self.occ.writes, [])

    def test_missing_binding_never_deletes_or_revokes(self):
        (self.state / "nextcloud-mount.json").unlink()
        self.occ.writes.clear()
        with self.assertRaises(support.nc.OccError):
            support.nc.remove_mount(self.occ, self.state)
        self.assertEqual(self.occ.writes, [])
        self.assertEqual(len(self.occ.mounts), 1)
        self.assertEqual(len(self.occ.scopes), 1)

    def test_replacement_backend_same_id_never_deletes_or_revokes(self):
        self.occ.mounts[0]["storage"] = NORMAL
        self.occ.writes.clear()
        with self.assertRaises(support.nc.OccError):
            support.nc.remove_mount(self.occ, self.state)
        self.assertEqual(self.occ.writes, [])
        self.assertEqual(len(self.occ.mounts), 1)
        self.assertEqual(len(self.occ.scopes), 1)

    def test_same_name_new_id_never_deletes_or_revokes(self):
        self.occ.mounts[0]["mount_id"] = 999
        self.occ.writes.clear()
        with self.assertRaises(support.nc.OccError):
            support.nc.remove_mount(self.occ, self.state)
        self.assertEqual(self.occ.writes, [])
        self.assertEqual(len(self.occ.mounts), 1)
        self.assertEqual(len(self.occ.scopes), 1)

    def test_duplicate_mount_never_deletes_or_revokes(self):
        self.occ.mounts.append(copy.deepcopy(self.occ.mounts[0]))
        self.occ.writes.clear()
        with self.assertRaises(support.nc.OccError):
            support.nc.remove_mount(self.occ, self.state)
        self.assertEqual(self.occ.writes, [])
        self.assertEqual(len(self.occ.mounts), 2)
        self.assertEqual(len(self.occ.scopes), 1)

    def test_changed_user_group_never_deletes_or_revokes(self):
        self.occ.mounts[0]["applicable_groups"] = ["lab-students"]
        self.occ.writes.clear()
        with self.assertRaises(support.nc.OccError):
            support.nc.remove_mount(self.occ, self.state)
        self.assertEqual(self.occ.writes, [])
        self.assertEqual(len(self.occ.mounts), 1)
        self.assertEqual(len(self.occ.scopes), 1)

    def test_new_authorization_never_deletes_or_revokes(self):
        support.ctl.rotate_state(self.state)
        self.occ.writes.clear()
        with self.assertRaises(support.nc.OccError):
            support.nc.remove_mount(self.occ, self.state)
        self.assertEqual(self.occ.writes, [])
        self.assertEqual(len(self.occ.mounts), 1)
        self.assertEqual(len(self.occ.scopes), 1)

    def test_remaining_different_name_mount_keeps_scope(self):
        other = copy.deepcopy(self.occ.mounts[0])
        other["mount_id"] = 777
        other["mount_point"] = "我的实验文件-2"
        self.occ.mounts.append(other)
        self.occ.writes.clear()
        removed = support.nc.remove_mount(self.occ, self.state)
        self.assertTrue(removed["removed"])
        self.assertFalse(removed["scope_revoked"])
        self.assertEqual(self.occ.writes, ["files_external:delete"])
        self.assertEqual(len(self.occ.mounts), 1)
        self.assertEqual(len(self.occ.scopes), 1)

    def test_delete_receipt_lost_retry_is_idempotent(self):
        self.occ.delete_receipt_lost = True
        self.occ.writes.clear()
        removed = support.nc.remove_mount(self.occ, self.state)
        self.assertTrue(removed["removed"])
        self.assertTrue(removed["scope_revoked"])
        self.assertEqual(self.occ.writes, ["files_external:delete", "lab_exchange_dav:revoke"])
        self.occ.writes.clear()
        replay = support.nc.remove_mount(self.occ, self.state)
        self.assertFalse(replay["removed"])
        self.assertEqual(self.occ.writes, [])

    def test_create_receipt_lost_records_binding_after_readback(self):
        other = support.temp_workspace("w4-r50-binding-create.")
        self.addCleanup(support.cleanup, other)
        state = support.make_single_state(other)
        occ = FakeOcc()
        occ.create_receipt_lost = True
        applied = support.nc.apply_mount(occ, state)
        self.assertEqual(applied["backend"], "lab-exchange-dav")
        self.assertTrue((state / "nextcloud-mount.json").exists())
        self.assertEqual(len(occ.scopes), 1)

    def test_adopt_restores_old_state_binding_without_mutation(self):
        (self.state / "nextcloud-mount.json").unlink()
        mount_id = self.occ.mounts[0]["mount_id"]
        self.occ.writes.clear()
        with self.assertRaises(support.nc.OccError):
            support.nc.remove_mount(self.occ, self.state)
        self.assertEqual(self.occ.writes, [])
        adopted = support.nc.adopt_mount(self.occ, self.state, mount_id)
        self.assertTrue(adopted["adopted"])
        self.assertTrue((self.state / "nextcloud-mount.json").exists())
        self.assertEqual(self.occ.writes, [])
        self.assertTrue(support.nc.remove_mount(self.occ, self.state)["removed"])

    # Compatibility with the older double-user plan path is exercised by
    # test_nextcloud.py and test_revoke.py; the binding code is the same.
    def test_normal_double_plan_apply_still_binds(self):
        other = support.temp_workspace("w4-r50-binding-double.")
        self.addCleanup(support.cleanup, other)
        fixtures = support.ROOT / "tests" / "fixtures.json"
        state = support.make_state(other, fixtures, "11111111111111111111111111111111")
        occ = FakeOcc()
        applied = support.nc.apply_mount(occ, state)
        binding = json.loads((state / "nextcloud-mount.json").read_text())
        self.assertEqual(binding["backend"], "dav")
        self.assertEqual(binding["mount_id"], applied["mount_id"])
        self.assertEqual(binding["storage"], NORMAL)

    def test_double_old_state_requires_explicit_adopt(self):
        other = support.temp_workspace("w4-r50-binding-double-adopt.")
        self.addCleanup(support.cleanup, other)
        fixtures = support.ROOT / "tests" / "fixtures.json"
        state = support.make_state(other, fixtures, "11111111111111111111111111111111")
        occ = FakeOcc()
        support.nc.apply_mount(occ, state)
        mount_id = occ.mounts[0]["mount_id"]
        (state / "nextcloud-mount.json").unlink()
        occ.writes.clear()
        with self.assertRaises(support.nc.OccError):
            support.nc.remove_mount(occ, state)
        self.assertEqual(occ.writes, [])
        adopted = support.nc.adopt_mount(occ, state, mount_id)
        self.assertTrue(adopted["adopted"])
        binding = json.loads((state / "nextcloud-mount.json").read_text())
        self.assertIs(binding["single_account"], False)
        self.assertTrue(support.nc.remove_mount(occ, state)["removed"])


if __name__ == "__main__":
    unittest.main()

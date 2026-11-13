import contextlib
import copy
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import storage
spec = importlib.util.spec_from_file_location("portal_storage", SCRIPTS / "portal-storage.py")
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


def example():
    return {"version": 1, "purpose": "production", "mountpoint": "/mnt/lab-data",
        "filesystem_uuid": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "storage_root": "/mnt/lab-data/lab-storage",
        "nfs_server": "nfs.example.org", "allowed_networks": ["192.0.2.20/32"], "public_capacity_mib": 1024,
        "users": [{"id": "11111111-1111-4111-8111-111111111111", "uid": 10000, "project_id": 100000, "quota_mib": 32, "inode_limit": 1024}]}


class LocalTree(storage.Tree):
    """Tests anchor to a private temporary directory; production has no such switch."""
    def __init__(self):
        super().__init__(os.getuid())

    @contextlib.contextmanager
    def root(self, path):
        Path(path).mkdir(mode=0o755, exist_ok=True)
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            self.trusted(fd)
            yield fd
        finally:
            os.close(fd)


class FakeQuota(storage.LinuxQuota):
    def __init__(self):
        self.projects, self.owners, self.quotas = {}, {}, {}
        self.enforced, self.fail_limit, self.assign_works = True, False, True
        self.published = []

    def state(self):
        return {"accounting": True, "enforcement": self.enforced}

    def quota(self, pid):
        return self.quotas.setdefault(pid, dict.fromkeys(("blocks", "softBlocks", "inodes", "softInodes", "bytesUsed", "inodesUsed"), 0)).copy()

    def limit(self, u):
        if self.fail_limit:
            raise RuntimeError("injected kernel quota failure")
        q = self.quota(u["project_id"])
        q.update({"blocks": u["quota_mib"] * 1024, "softBlocks": u["quota_mib"] * 1024,
            "inodes": u["inode_limit"], "softInodes": u["inode_limit"]})
        self.quotas[u["project_id"]] = q

    def project(self, fd):
        return self.projects.get(os.fstat(fd).st_ino, {"projectID": 0, "inherit": False})

    def assign(self, fd, project):
        if self.assign_works:
            self.projects[os.fstat(fd).st_ino] = {"projectID": project, "inherit": True}

    def owner(self, fd):
        st = os.fstat(fd)
        return (*self.owners.get(st.st_ino, (st.st_uid, st.st_gid)), stat.S_IMODE(st.st_mode))

    def publish(self, fd, uid):
        self.owners[os.fstat(fd).st_ino] = (uid, uid)
        os.fchmod(fd, 0o700)
        self.published.append(uid)


class ContractTests(unittest.TestCase):
    def test_duplicate_json_fields_and_nonfinite_values_are_not_accepted(self):
        for value in ('{"uid":10000,"uid":10001}', '{"quota_mib":NaN}', '{"version":Infinity}'):
            with self.subTest(value=value), self.assertRaises(ValueError): storage.strict_json(value)

    def test_malformed_inputs_fail_before_paths_or_shell_arguments(self):
        changes = [("version", True), ("purpose", "demo"), ("mountpoint", "/mnt/../data"),
            ("storage_root", "/mnt/lab-data"), ("storage_root", "/mnt/lab-data2/home"),
            ("storage_root", "/mnt/lab-data/a\n(rw)"), ("storage_root", "/mnt/lab-data//home"),
            ("nfs_server", "server;id"), ("nfs_server", "bad#handle"), ("filesystem_uuid", "bad"),
            ("allowed_networks", ["0.0.0.0/0"]), ("allowed_networks", ["192.0.2.0/24", "192.0.2.1/32"])]
        for key, value in changes:
            with self.subTest(key=key, value=value), self.assertRaises((ValueError, TypeError)):
                c = example(); c[key] = value; storage.config(c)
        for key, value in (("id", "00000000-0000-0000-0000-000000000000"), ("uid", 65534),
            ("uid", True), ("project_id", 0), ("quota_mib", 0), ("inode_limit", -1)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                c = example(); c["users"][0][key] = value; storage.config(c)

    def test_duplicate_id_uid_project_and_extra_client_owned_bindings_rejected(self):
        for key in ("id", "uid", "project_id"):
            c = example(); u = {**c["users"][0], "id": "22222222-2222-4222-8222-222222222222", "uid": 10001, "project_id": 100001}
            u[key] = c["users"][0][key]; c["users"].append(u)
            with self.assertRaises(ValueError): storage.config(c)
        c = example(); c["users"][0]["namespace"] = "other-owner"
        with self.assertRaises(ValueError): storage.config(c)

    def test_static_retention_and_read_only_contract(self):
        c = storage.config(example()); rendered = cli.render(c)
        entries = rendered["volumes.json"]["items"]
        self.assertEqual(len(entries), 6)
        for pv, pvc in zip(entries[::2], entries[1::2]):
            self.assertEqual(pv["spec"]["persistentVolumeReclaimPolicy"], "Retain")
            self.assertEqual(pv["spec"]["claimRef"], {"namespace": pvc["metadata"]["namespace"], "name": pvc["metadata"]["name"]})
            self.assertEqual(pvc["spec"]["volumeName"], pv["metadata"]["name"])
            self.assertEqual(pvc["metadata"]["namespace"], "coder-u-11111111-1111-4111-8111-111111111111")
            self.assertEqual(pv["metadata"]["labels"]["lab.example/owner-id"], "11111111-1111-4111-8111-111111111111")
            self.assertNotIn("ownerReferences", pvc["metadata"])
            attrs = pv["spec"]["csi"]["volumeAttributes"]
            self.assertEqual(set(attrs), {"server", "share", "mountPermissions"})
            if pvc["metadata"]["name"] in ("models", "datasets"):
                self.assertTrue(pv["spec"]["csi"]["readOnly"])
                self.assertIn("ro", pv["spec"]["mountOptions"])
        exports = rendered["lab-storage.exports"]
        self.assertNotIn("no_root_squash", exports)
        self.assertEqual(exports.count("root_squash"), 3)
        self.assertIn("ro,sync,root_squash", exports)
        self.assertNotIn(c["storage_root"] + "/users ", exports)
        self.assertEqual(rendered["integration.json"]["csiFsGroupPolicyRequired"], "None")
        for option in ("udp=n", "vers3=n", "vers4.0=n", "tcp=y", "vers4.1=y"):
            self.assertIn(option, rendered["lab-storage-nfs.conf"])


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.c = storage.config(example())
        self.c["mountpoint"] = self.temp.name
        self.c["storage_root"] = str(Path(self.temp.name) / "owned")
        self.backend, self.tree = FakeQuota(), LocalTree()
        self.home = Path(self.c["storage_root"]) / "users/11111111111141118111111111111111/home"

    def apply(self):
        return storage.prepare(self.c, self.backend, self.tree)

    def test_idempotent_prepare_preserves_checkpoint_and_child_permissions(self):
        self.apply()
        file = self.home / "checkpoint"; file.write_text("keep me"); file.chmod(0o640)
        self.apply()
        self.assertEqual(file.read_text(), "keep me")
        self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o640)
        self.assertEqual(self.backend.published, [10000])
        self.assertEqual(self.backend.quota(100000)["blocks"], 32 * 1024)

    def test_disabled_enforcement_has_no_directory_side_effect(self):
        self.backend.enforced = False
        with self.assertRaises(ValueError): self.apply()
        self.assertFalse(Path(self.c["storage_root"]).exists())

    def test_interruption_reserves_binding_but_never_exposes_unlimited_home(self):
        self.backend.fail_limit = True
        with self.assertRaises(RuntimeError): self.apply()
        self.assertEqual(self.backend.published, [])
        registry = Path(self.c["storage_root"]) / ".control/registry.json"
        self.assertEqual(json.loads(registry.read_text())["bindings"], self.c["users"])
        self.backend.fail_limit = False
        self.apply()
        self.assertEqual(self.backend.published, [10000])

    def test_project_assignment_must_be_read_back_before_publish(self):
        self.backend.assign_works = False
        with self.assertRaises(ValueError): self.apply()
        self.assertEqual(self.backend.published, [])

    def test_binding_reassignment_removal_and_shrinking_fail(self):
        self.apply()
        for key, value in (("uid", 10001), ("project_id", 100001), ("quota_mib", 16), ("inode_limit", 512)):
            original = copy.deepcopy(self.c)
            self.c["users"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): self.apply()
            self.c = original
        original = copy.deepcopy(self.c)
        self.c["users"][0]["id"] = "22222222-2222-4222-8222-222222222222"
        with self.assertRaises(ValueError): self.apply()
        self.c = original
        self.c["users"][0]["quota_mib"] = 64
        self.apply(); self.assertEqual(self.backend.quota(100000)["blocks"], 64 * 1024)

    def test_unknown_existing_data_and_project_collision_not_adopted(self):
        root = Path(self.c["storage_root"]); root.mkdir(); (root / "foreign").write_text("preserve")
        with self.assertRaises(ValueError): self.apply()
        self.assertEqual((root / "foreign").read_text(), "preserve")
        (root / "foreign").unlink()
        self.backend.quotas[100000] = {**self.backend.quota(100000), "bytesUsed": 1}
        with self.assertRaises(ValueError): self.apply()
        self.assertFalse(self.home.exists())

    def test_symlink_home_registry_and_hardlink_registry_are_rejected(self):
        self.apply()
        self.home.rmdir(); self.home.symlink_to(self.temp.name, target_is_directory=True)
        with self.assertRaises(OSError): self.apply()
        self.home.unlink(); self.home.mkdir(mode=0o700)
        registry = Path(self.c["storage_root"]) / ".control/registry.json"
        os.link(registry, registry.with_name("alias"))
        with self.assertRaises(ValueError): self.apply()
        registry.with_name("alias").unlink()
        content = registry.read_text(); registry.unlink()
        victim = Path(self.temp.name) / "victim"; victim.write_text(content)
        registry.symlink_to(victim)
        with self.assertRaises(OSError): self.apply()
        self.assertEqual(victim.read_text(), content)

    def test_writable_administrator_parent_is_rejected(self):
        self.apply()
        (self.home.parent).chmod(0o777)
        with self.assertRaises(ValueError): self.apply()

    def test_mismatched_home_project_or_owner_is_not_repaired(self):
        self.apply(); ino = self.home.stat().st_ino
        self.backend.owners[ino] = (10001, 10001)
        with self.assertRaises(ValueError): self.apply()
        self.backend.owners[ino] = (10000, 10000)
        self.backend.projects[ino] = {"projectID": 100001, "inherit": True}
        with self.assertRaises(ValueError): self.apply()


if __name__ == "__main__":
    unittest.main()

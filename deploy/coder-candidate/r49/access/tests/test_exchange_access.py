import hashlib
import os
import tempfile
import unittest
import uuid
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from access.contract import AccessDenied, Binding, BindingRegistry, ContractError
from access.nextcloud import NextcloudAdapter, external_storage_plan
from access.store import ConflictError, Disconnected, ExchangeService, ExchangeStore, UnsafePathError
from access.workspace import ExplicitTransfer, workspace_plan


def synthetic_binding(posix, label):
    return Binding(
        storage_id=BindingRegistry.new_storage_id(),
        coder_uuid=str(uuid.uuid4()),
        nc_uid=label,
        posix_uid=posix,
        enabled=True,
        generation=1,
    )


class ExchangeAccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "nas-root"
        self.a = synthetic_binding(31011, "nc-a")
        self.b = synthetic_binding(31012, "nc-b")
        self.registry = BindingRegistry([self.a, self.b])
        self.store = ExchangeStore(self.root)
        self.service = ExchangeService(self.registry, self.store)
        self.ws_a = self.service.workspace_session(self.a.coder_uuid)
        self.ws_b = self.service.workspace_session(self.b.coder_uuid)
        self.nc_a = self.service.nextcloud_session(self.a.nc_uid)
        self.nc_b = self.service.nextcloud_session(self.b.nc_uid)

    def tearDown(self):
        self.tmp.cleanup()

    def test_two_sides_share_files_rename_delete_refresh(self):
        self.ws_a.write("inputs/样本.csv", b"a,b\n1,2\n")
        self.assertEqual([f.path for f in self.nc_a.refresh()], ["inputs/样本.csv"])
        self.assertEqual(self.nc_a.read("inputs/样本.csv"), b"a,b\n1,2\n")
        self.nc_a.write("results/指标.csv", b"metric,value\nacc,0.9\n")
        self.assertIn("results/指标.csv", [f.path for f in self.ws_a.list()])
        self.ws_a.rename("inputs/样本.csv", "inputs/样本-renamed.csv")
        self.assertEqual([f.path for f in self.nc_a.list()], ["inputs/样本-renamed.csv", "results/指标.csv"])
        self.nc_a.delete("results/指标.csv")
        self.assertEqual([f.path for f in self.ws_a.list()], ["inputs/样本-renamed.csv"])

    def test_cross_user_and_binding_root_are_not_reachable(self):
        self.ws_a.write("secret.txt", b"only-a")
        self.ws_b.write("b-only.txt", b"only-b")
        self.assertEqual([f.path for f in self.ws_a.list()], ["secret.txt"])
        self.assertEqual([f.path for f in self.nc_b.list()], ["b-only.txt"])
        self.assertNotIn("b-only.txt", [f.path for f in self.nc_a.list()])
        self.assertNotIn("secret.txt", [f.path for f in self.ws_b.list()])
        with self.assertRaises(UnsafePathError):
            self.nc_b.read("../" + self.a.storage_id + "/secret.txt")
        with self.assertRaises(UnsafePathError):
            self.ws_a.write("../" + self.b.storage_id + "/x", b"x")
        with self.assertRaises(UnsafePathError):
            self.ws_a.write("/etc/passwd", b"x")
        with self.assertRaises(UnsafePathError):
            self.ws_a.write("a/../../x", b"x")
        with self.assertRaises(UnsafePathError):
            self.ws_a.write(".upload-hidden.part", b"x")

    def test_symlink_is_rejected(self):
        target = self.ws_a
        target.write("real.txt", b"real")
        root = self.root / self.a.storage_id
        os.symlink("/etc/passwd", root / "escape-link")
        with self.assertRaises(UnsafePathError):
            self.ws_a.list()
        with self.assertRaises(UnsafePathError):
            self.ws_a.write("escape-link", b"x")

    def test_same_name_conflict_preserves_original(self):
        self.ws_a.write("same.txt", b"first")
        with self.assertRaises(ConflictError):
            self.nc_a.write("same.txt", b"second")
        self.assertEqual(self.ws_a.read("same.txt"), b"first")
        # Identical retry is idempotent.
        self.nc_a.write("same.txt", b"first")

    def test_interrupted_upload_leaves_no_visible_partial(self):
        with self.assertRaises(Disconnected):
            self.ws_a.write("big.bin", b"x" * 100, chunks=[b"x" * 10, b"x" * 90], disconnect_after=25)
        self.assertEqual(self.ws_a.list(), [])
        self.assertEqual(self.nc_a.list(), [])
        self.assertFalse((self.root / self.a.storage_id / "big.bin").exists())
        self.assertEqual(list((self.root / self.a.storage_id).glob(".upload-*")), [])

    def test_disabled_or_replaced_binding_rejects_old_sessions(self):
        self.ws_a.write("x.txt", b"x")
        self.registry.disable(self.a.storage_id)
        with self.assertRaises(AccessDenied):
            self.ws_a.list()
        with self.assertRaises(AccessDenied):
            self.nc_a.list()
        with self.assertRaises(AccessDenied):
            self.ws_a.write("x.txt", b"y")
        with self.assertRaises(AccessDenied):
            self.service.workspace_session(self.a.coder_uuid)
        # The other user's binding remains usable.
        self.nc_b.write("still.txt", b"ok")

    def test_default_off_workspace_nextcloud_and_mount_guards(self):
        self.assertEqual(workspace_plan(self.a, owner_coder_uuid=self.a.coder_uuid)["mode"], "disabled")
        self.assertEqual(external_storage_plan(self.a, base_url="http://internal", credential_ref="secret/ref")["mode"], "disabled")
        plan = workspace_plan(self.a, owner_coder_uuid=self.a.coder_uuid, enabled=True)
        self.assertEqual(plan["mode"], "mount")
        self.assertEqual(plan["mounts"][0]["path"], "/exchange")
        self.assertEqual(plan["mounts"][0]["name_kind"], "persistentVolumeClaim")
        self.assertTrue(plan["mounts"][0]["claim_prebound"])
        self.assertNotIn("emptyDir", str(plan))
        with self.assertRaises(ValueError):
            workspace_plan(self.a, owner_coder_uuid=self.a.coder_uuid, claim="other-claim", enabled=True)
        with self.assertRaises(PermissionError):
            workspace_plan(self.a, owner_coder_uuid=self.b.coder_uuid, enabled=True)
        fallback = workspace_plan(self.a, owner_coder_uuid=self.a.coder_uuid, enabled=True, isolated_available=False)
        self.assertEqual(fallback["mode"], "import_export")
        self.assertEqual(fallback["mounts"], [])

    def test_nextcloud_plan_has_server_credentials_and_no_sharing(self):
        plan = external_storage_plan(self.a, base_url="http://internal/webdav", credential_ref="secret/exchange-a", enabled=True)
        self.assertEqual(plan["name"], "我的实验文件")
        self.assertFalse(plan["enable_sharing"])
        self.assertFalse(plan["share_disabled"] is False)
        self.assertEqual(plan["credential_ref"], "secret/exchange-a")
        self.assertNotIn("password", " ".join(plan.keys()).lower())
        self.assertEqual(plan["root"], "/" + self.a.storage_id)
        adapter = NextcloudAdapter(self.service, base_url="http://internal/webdav", credential_ref="secret/exchange-a", enabled=True)
        with self.assertRaises(PermissionError):
            adapter.share()
        self.assertIsNotNone(adapter.session(self.b.nc_uid))
        for bad_root in ("/", "//" + self.a.storage_id, "/" + self.b.storage_id,
                         "/" + self.a.storage_id + "/", "/%73" + self.a.storage_id[3:],
                         "/" + self.a.storage_id.upper(), "/./" + self.a.storage_id,
                         "/../" + self.a.storage_id, "/" + self.a.storage_id + "/x"):
            with self.assertRaises(ValueError, msg=bad_root):
                external_storage_plan(self.a, base_url="http://internal/webdav",
                                      credential_ref="secret/exchange-a", root=bad_root, enabled=True)

    def test_adapter_closed_after_establishment_rejects_old_sessions_and_refresh(self):
        self.ws_a.write("sample", b"abc")
        adapter = NextcloudAdapter(self.service, base_url="http://internal/webdav",
                                   credential_ref="secret/exchange-a")
        self.assertEqual(adapter.mount_plan(self.a.nc_uid)["mode"], "disabled")
        with self.assertRaises(PermissionError):
            adapter.session(self.a.nc_uid)
        with self.assertRaises(PermissionError):
            adapter.refresh(self.a.nc_uid)
        self.assertEqual(self.ws_a.read("sample"), b"abc")  # workspace auth is independent
        adapter.enabled = True
        session_a = adapter.session(self.a.nc_uid)
        session_b = adapter.session(self.b.nc_uid)
        session_a.write("a-file", b"a")
        self.assertEqual(session_b.list(), [])
        adapter.enabled = False
        with self.assertRaises(PermissionError):
            session_a.read("a-file")
        with self.assertRaises(PermissionError):
            session_a.refresh()
        with self.assertRaises(PermissionError):
            adapter.refresh(self.a.nc_uid)
        self.assertEqual(self.store.list_files(self.b.storage_id), [])
        adapter.enabled = True
        with self.assertRaises(PermissionError):
            session_a.read("a-file")
        fresh = adapter.session(self.a.nc_uid)
        self.assertEqual(fresh.read("a-file"), b"a")

    def test_short_chunks_checksum_and_stop_during_upload(self):
        with self.assertRaises(ValueError):
            self.ws_a.write("partial", b"abc", chunks=[b"a"])
        self.assertEqual(self.nc_a.list(), [])
        with self.assertRaises(ValueError):
            self.ws_a.write("summary", b"abc", expected_sha256="0" * 64)
        self.assertEqual(self.nc_a.list(), [])
        self.ws_a.write("good", b"abc", expected_sha256=hashlib.sha256(b"abc").hexdigest())
        self.assertEqual(self.nc_a.read("good"), b"abc")
        def chunks():
            yield b"a"
            self.registry.disable(self.a.storage_id)
            yield b"b"
        with self.assertRaises(AccessDenied):
            self.ws_a.write("revoked", b"ab", chunks=chunks())
        self.assertFalse((self.root / self.a.storage_id / "revoked").exists())
        self.assertEqual(list((self.root / self.a.storage_id).glob(".upload-*")), [])

    def test_rename_and_concurrent_target_do_not_overwrite(self):
        self.ws_a.write("source", b"src")
        self.ws_a.write("target", b"original")
        with self.assertRaises(ConflictError):
            self.ws_a.rename("source", "target")
        self.assertEqual(self.ws_a.read("source"), b"src")
        self.assertEqual(self.ws_a.read("target"), b"original")
        self.ws_a.rename("source", "moved")
        self.assertEqual(self.ws_a.read("moved"), b"src")
        with self.assertRaises(FileNotFoundError):
            self.ws_a.read("source")

    def test_uid_range_boundaries(self):
        for uid in (1000, 2147483646):
            Binding(BindingRegistry.new_storage_id(), str(uuid.uuid4()), "n" + str(uid), uid).validate()
        for uid in (0, 99, 999, 2147483647):
            with self.assertRaises(ContractError):
                Binding(BindingRegistry.new_storage_id(), str(uuid.uuid4()), "bad" + str(uid), uid).validate()

    def test_contract_rejects_service_uid_and_duplicates(self):
        with self.assertRaises(ContractError):
            Binding(BindingRegistry.new_storage_id(), str(uuid.uuid4()), "n", 99).validate()
        with self.assertRaises(ContractError):
            Binding("NOTHEX", str(uuid.uuid4()), "n", 31011).validate()
        with self.assertRaises(ContractError):
            BindingRegistry([self.a, Binding(self.a.storage_id, str(uuid.uuid4()), "other", 31013)])

    def test_explicit_transfer_selected_files_and_symlink_rejection(self):
        self.ws_a.write("one.txt", b"1")
        self.ws_a.write("two.txt", b"2")
        local = Path(self.tmp.name) / "local"
        out = local / "export"
        transfer = ExplicitTransfer(self.nc_a, local)
        with self.assertRaises(ValueError):
            transfer.export(out)  # no explicit selection
        with self.assertRaises(UnsafePathError):
            transfer.export(out, selected=["../" + self.a.storage_id + "/one.txt"])
        with self.assertRaises(PermissionError):
            transfer.export(Path(self.tmp.name) / "outside", selected=["one.txt"])
        written = transfer.export(out, selected=["one.txt"])
        self.assertEqual(written, ["one.txt"])
        self.assertEqual((out / "one.txt").read_bytes(), b"1")
        self.assertFalse((out / "two.txt").exists())
        src = local / "import"
        src.mkdir(); (src / "new.txt").write_bytes(b"new")
        with self.assertRaises(ValueError):
            transfer.import_from(src)
        with self.assertRaises(UnsafePathError):
            (src / "link").symlink_to("/etc/passwd")
            transfer.import_from(src, selected=["link"])
        (src / "link").unlink()
        written = transfer.import_from(src, selected=["new.txt"])
        self.assertEqual(written, ["new.txt"])
        self.assertEqual(self.ws_a.read("new.txt"), b"new")
        # A dangling symlink in a parent component is rejected too.
        dangling_dir = local / "dangling"
        dangling_dir.symlink_to(local / "missing")
        with self.assertRaises(UnsafePathError):
            transfer.import_from(dangling_dir, selected=["x"])

    def test_failed_binding_read_does_not_create_another_root(self):
        self.assertFalse((self.root / self.b.storage_id).exists())
        self.nc_b.list()
        self.assertTrue((self.root / self.b.storage_id).is_dir())


    def test_concurrent_same_name_upload_never_overwrites(self):
        import threading
        barrier = threading.Barrier(2)
        results = []
        errors = []
        def worker(payload):
            barrier.wait()
            try:
                results.append(self.ws_a.write("race.txt", payload).sha256)
            except ConflictError as exc:
                errors.append(exc)
        threads = [threading.Thread(target=worker, args=(b"one",)),
                   threading.Thread(target=worker, args=(b"two",))]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(len(results), 1, (results, errors))
        self.assertEqual(len(errors), 1)
        self.assertIn(self.ws_a.read("race.txt"), (b"one", b"two"))


if __name__ == "__main__":
    unittest.main()

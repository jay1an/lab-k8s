import json, sqlite3, sys, tempfile, threading, unittest, uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from registry import (
    Registry, BindingEvidence, SubjectLinkEvidence, Binding, Authorization,
    MissingIdentity, BindingConflict, UntrustedEvidence, IdentityInactive,
    SubjectLinkError, BindingNotFound, AuthorizationDenied, InvalidEvidence,
    refusal_reason, validate_minimal_binding,
)

ISSUER = "https://idp.example.invalid/realms/lab"
A = "sub-student-a"
B = "sub-student-b"
def uid(i): return str(uuid.UUID(int=i))
def ev(subject=A, coder=1, nc="nc-a", posix=1001, storage="a"*32, **kw):
    attester=kw.pop("attester", "synthetic-issuer")
    return BindingEvidence(ISSUER, subject, uid(coder), nc, posix, storage_id=storage,
                           attester=attester, **kw)

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.db = str(Path(self.tmp.name)/"bindings.sqlite")
        self.r = Registry(self.db, ["synthetic-issuer", "synthetic-backend"], restore_attesters=["synthetic-issuer", "synthetic-backend"])
    def tearDown(self):
        self.r.close(); self.tmp.cleanup()

    def test_minimal_contract_and_export_no_path_or_secret(self):
        b = self.r.register(ev(workspaces=("ws-1", "ws-2")))
        self.assertEqual(set(b.contract_dict()), {"storage_id","coder_uuid","nc_uid","posix_uid","enabled","generation"})
        self.assertTrue(validate_minimal_binding(b.contract_dict()))
        out = self.r.export_bindings()
        self.assertEqual(out, [b.contract_dict()])
        blob = json.dumps(self.r.snapshot())
        self.assertNotIn("path", blob); self.assertNotIn("secret", blob); self.assertNotIn("key", blob)
        self.assertEqual(self.r.workspaces(b.storage_id), ["ws-1","ws-2"])

    def test_missing_and_untrusted_identity_rejected(self):
        with self.assertRaises(MissingIdentity):
            self.r.register(BindingEvidence("", A, uid(1), "nc-a", 1001, storage_id="a"*32, attester="synthetic-issuer"))
        with self.assertRaises(MissingIdentity):
            self.r.register(ev(subject=""))
        with self.assertRaises(MissingIdentity):
            self.r.register(ev(nc=""))
        with self.assertRaises(UntrustedEvidence):
            self.r.register(ev(attester="untrusted"))
        with self.assertRaises(IdentityInactive):
            self.r.register(ev(active=False))
        with self.assertRaises(IdentityInactive):
            self.r.register(ev(group_present=False))

    def test_unique_fields_conflict_and_names_never_infer_identity(self):
        b = self.r.register(ev())
        for kw in ({"coder":2}, {"nc":"other"}, {"posix":1002}, {"storage":"b"*32}):
            with self.assertRaises(BindingConflict):
                self.r.register(ev(subject="sub-other", **kw))
        # Same human-looking display name/email with a different immutable subject
        # is a different identity, not an inferred match.
        b2 = self.r.register(ev(subject=B, coder=2, nc="nc-b", posix=1002, storage="c"*32,
                                   name="Same Name", email="same@example.invalid", login="same"))
        self.assertNotEqual(b.storage_id, b2.storage_id)
        self.assertIsNone(self.r.get_by_subject(ISSUER, "same@example.invalid"))
        with self.assertRaises(BindingConflict):
            self.r.register(ev(coder=2, subject="sub-new", nc="nc-new", posix=1003, storage="d"*32))

    def test_exact_duplicate_is_idempotent_and_concurrent_duplicate_is_single(self):
        b = self.r.register(ev())
        self.assertEqual(self.r.register(ev()), b)
        barrier = threading.Barrier(8); results=[]; errors=[]
        def worker(i):
            barrier.wait()
            try: results.append(self.r.register(ev(subject=f"sub-c{i}", coder=100+i, nc=f"nc-c{i}", posix=2000+i, storage=None)))
            except Exception as e: errors.append(e)
        ts=[threading.Thread(target=worker,args=(i,)) for i in range(8)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(len(results), 8, errors)
        self.assertEqual(len({x.storage_id for x in results}), 8)

    def test_subject_correlation_is_never_name_based(self):
        # Different client subject strings cannot be directly linked.
        with self.assertRaises(SubjectLinkError):
            self.r.register(ev(client_subjects={"coder": "client-sub-a", "nextcloud": "client-sub-b"}))
        self.r.record_subject_link(SubjectLinkEvidence(ISSUER, A, "client-sub-a", "synthetic-issuer"))
        self.r.record_subject_link(SubjectLinkEvidence(ISSUER, A, "client-sub-b", "synthetic-issuer"))
        b = self.r.register(ev(client_subjects={"coder": "client-sub-a", "nextcloud": "client-sub-b"}))
        self.assertEqual(b.nc_uid, "nc-a")
        same_client = self.r.register(ev(subject=B, coder=2, nc="nc-b", posix=1002, storage="c"*32,
                                          client_subjects={"coder": B, "nextcloud": B}, login="other"))
        self.assertEqual(same_client.generation, 1)

    def test_membership_disable_revoke_generation_and_replay(self):
        b = self.r.register(ev(workspaces=("ws-1","ws-2")))
        auth = self.r.authorize(b.storage_id, "ws-1", b.generation)
        self.assertTrue(self.r.validate_authorization(auth))
        b2 = self.r.set_membership(ISSUER, A, False, "synthetic-issuer")
        self.assertFalse(b2.enabled); self.assertEqual(b2.generation, b.generation+1)
        with self.assertRaises(AuthorizationDenied): self.r.authorize(b.storage_id, "ws-1", b.generation)
        self.assertFalse(self.r.validate_authorization(auth))
        plan = self.r.mount_revocation_plan()
        self.assertEqual(plan, [{"storage_id": b.storage_id, "generation": b2.generation, "workspaces": ["ws-1","ws-2"], "action": "unmount"}])
        with self.assertRaises(AuthorizationDenied): self.r.authorize(b.storage_id, "ws-2", b2.generation)
        # clearing manual revocation does not override a removed group
        b3 = self.r.enable(b.storage_id, "synthetic-issuer")
        self.assertFalse(b3.enabled)
        b4 = self.r.set_membership(ISSUER, A, True, "synthetic-issuer")
        self.assertTrue(b4.enabled); self.assertEqual(b4.generation, b3.generation+1)
        self.assertFalse(self.r.validate_authorization(auth))
        self.assertEqual(self.r.mount_revocation_plan(), [])
        b5 = self.r.revoke(b.storage_id, "synthetic-backend", "manual")
        self.assertEqual(b5.generation, b4.generation+1); self.assertFalse(b5.enabled)
        self.assertEqual(len(self.r.mount_revocation_plan()), 1)
        b6 = self.r.set_membership(ISSUER, A, True, "synthetic-issuer")
        self.assertFalse(b6.enabled)
        b7 = self.r.set_active(ISSUER, A, True, "synthetic-issuer")
        self.assertFalse(b7.enabled)
        b8 = self.r.restore(b.storage_id, "synthetic-issuer")
        self.assertTrue(b8.enabled)

    def test_multi_workspace_isolation_and_orderly_unmount(self):
        b = self.r.register(ev(workspaces=("ws-a","ws-b")))
        self.assertEqual(self.r.authorize(b.storage_id, "ws-a", b.generation).workspace_id, "ws-a")
        self.assertEqual(self.r.authorize(b.storage_id, "ws-b", b.generation).workspace_id, "ws-b")
        with self.assertRaises(AuthorizationDenied): self.r.authorize(b.storage_id, "ws-missing", b.generation)
        with self.assertRaises(BindingConflict):
            self.r.register(ev(subject=B, coder=2, nc="nc-b", posix=1002, storage="b"*32, workspaces=("ws-a",)))
        self.r.set_active(ISSUER, A, False, "synthetic-issuer")
        self.assertEqual(self.r.workspaces(b.storage_id), ["ws-a","ws-b"])
        self.assertEqual(self.r.snapshot()["revocations"][0]["workspaces"], ["ws-a","ws-b"])

    def test_refusal_is_minimal_and_old_grant_cannot_be_replayed(self):
        b = self.r.register(ev(workspaces=("ws-1",)))
        old = self.r.authorize(b.storage_id, "ws-1", b.generation)
        self.r.revoke(b.storage_id, "synthetic-issuer", "membership removed")
        self.assertFalse(self.r.validate_authorization(old))
        with self.assertRaises(AuthorizationDenied) as cm:
            self.r.authorize(b.storage_id, "ws-1", old.generation)
        self.assertEqual(refusal_reason(cm.exception), {"error":{"code":"authorization_denied"}})
        with self.assertRaises(BindingNotFound): self.r.revoke("f"*32, "synthetic-issuer")

    def test_flags_are_independent_and_interleaved_events_never_reenable(self):
        b = self.r.register(ev(workspaces=("ws-a",)))
        auth = self.r.authorize(b.storage_id, "ws-a", b.generation)
        self.assertTrue(self.r.validate_authorization(auth))
        b2 = self.r.set_active(ISSUER, A, False, "synthetic-issuer")
        self.assertFalse(b2.enabled)
        b3 = self.r.set_membership(ISSUER, A, True, "synthetic-issuer")
        self.assertFalse(b3.enabled); self.assertEqual(b3.generation, b.generation+2)
        self.assertFalse(self.r.validate_authorization(auth))
        self.assertNotEqual(self.r.mount_revocation_plan(), [])
        b4 = self.r.set_active(ISSUER, A, True, "synthetic-issuer")
        self.assertTrue(b4.enabled)
        self.assertFalse(self.r.validate_authorization(auth))
        b5 = self.r.revoke(b.storage_id, "synthetic-issuer")
        self.assertFalse(b5.enabled)
        b6 = self.r.set_membership(ISSUER, A, True, "synthetic-issuer")
        self.assertFalse(b6.enabled)
        b7 = self.r.set_active(ISSUER, A, True, "synthetic-issuer")
        self.assertFalse(b7.enabled)
        b8 = self.r.restore(b.storage_id, "synthetic-issuer")
        self.assertTrue(b8.enabled)
        self.assertTrue(self.r.authorize(b.storage_id, "ws-a", b8.generation))

    def test_ordinary_uid_and_identity_shape_rejected(self):
        for bad in (99, 999, 0, 2147483647, True):
            with self.assertRaises(InvalidEvidence):
                self.r.register(ev(posix=bad, storage="e"*32, nc="nc-e", coder=9, subject="sub-e"))
        for bad_ev in (
            BindingEvidence(ISSUER, A, "00000000-0000-4000-8000-00000000000A", "nc-a", 1001, storage_id="f"*32, attester="synthetic-issuer"),
            BindingEvidence(ISSUER, A, uid(1), "bad/uid", 1001, storage_id="f"*32, attester="synthetic-issuer"),
            BindingEvidence(ISSUER, A, uid(1), ".hidden", 1001, storage_id="f"*32, attester="synthetic-issuer"),
        ):
            with self.assertRaises(InvalidEvidence):
                self.r.register(bad_ev)
        b = self.r.register(ev()).contract_dict()
        bad = dict(b); bad["posix_uid"] = 99
        self.assertFalse(validate_minimal_binding(bad))
        bad2 = dict(b); bad2["coder_uuid"] = "00000000-0000-4000-8000-00000000000A"
        self.assertFalse(validate_minimal_binding(bad2))

    def test_old_sqlite_schema_is_migrated_safely(self):
        import sqlite3
        path = str(Path(self.tmp.name)/"old.sqlite")
        conn = sqlite3.connect(path)
        conn.executescript('''
        CREATE TABLE bindings(storage_id TEXT PRIMARY KEY, issuer TEXT NOT NULL, subject TEXT NOT NULL, coder_uuid TEXT NOT NULL UNIQUE, nc_uid TEXT NOT NULL UNIQUE, posix_uid INTEGER NOT NULL UNIQUE, enabled INTEGER NOT NULL, generation INTEGER NOT NULL, attester TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(issuer,subject));
        CREATE TABLE workspaces(storage_id TEXT NOT NULL, workspace_id TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL, generation INTEGER NOT NULL, PRIMARY KEY(storage_id,workspace_id));
        CREATE TABLE subject_links(issuer TEXT NOT NULL,left_subject TEXT NOT NULL,right_subject TEXT NOT NULL,attester TEXT NOT NULL,PRIMARY KEY(issuer,left_subject,right_subject));
        ''')
        conn.execute("INSERT INTO bindings VALUES(?,?,?,?,?,?,?,?,?,?,?)", ("d"*32, ISSUER, A, uid(1), "nc-a", 1001, 0, 5, "synthetic-issuer", "t", "t"))
        conn.commit(); conn.close()
        old = Registry(path, ["synthetic-issuer"])
        try:
            b = old.get("d"*32); self.assertIsNotNone(b); self.assertFalse(b.enabled); self.assertEqual(b.generation, 5)
            self.assertEqual(len(old.mount_revocation_plan()), 1)
            self.assertTrue(old.restore("d"*32, "synthetic-issuer").enabled)
        finally: old.close()

    def test_non_boolean_status_events_leave_state_unchanged(self):
        b = self.r.register(ev(workspaces=("ws-x",)))
        auth = self.r.authorize(b.storage_id, "ws-x", b.generation)
        for method, args in ((self.r.set_active, (ISSUER, A)), (self.r.set_membership, (ISSUER, A))):
            for bad in ("false", "true", 0, 1, None, [], {}):
                before = self.r.get(b.storage_id)
                with self.assertRaises(InvalidEvidence):
                    method(*args, bad, "synthetic-issuer")
                after = self.r.get(b.storage_id)
                self.assertEqual(after, before)
                self.assertTrue(after.enabled)
                self.assertEqual(self.r.workspaces(b.storage_id), ["ws-x"])
                self.assertTrue(self.r.validate_authorization(auth))
        for bad in ("false", "true", 0, 1, None):
            with self.assertRaises(InvalidEvidence):
                self.r.register(ev(subject="sub-bad", coder=7, nc="nc-bad", posix=1777, storage="7"*32, active=bad))
            with self.assertRaises(InvalidEvidence):
                self.r.register(ev(subject="sub-bad", coder=7, nc="nc-bad", posix=1777, storage="7"*32, group_present=bad))

    def test_explicit_restore_requires_recovery_attester(self):
        path = str(Path(self.tmp.name)/"restore.sqlite")
        reg = Registry(path, ["synthetic-sync"], restore_attesters=["synthetic-recovery"])
        try:
            b = reg.register(ev(storage="8"*32, subject="sub-restore", attester="synthetic-sync"))
            b1 = reg.set_active(ISSUER, "sub-restore", False, "synthetic-sync")
            with self.assertRaises(UntrustedEvidence):
                reg.restore(b.storage_id, "synthetic-sync")
            self.assertFalse(reg.get(b.storage_id).enabled)
            b2 = reg.restore(b.storage_id, "synthetic-recovery")
            self.assertTrue(b2.enabled); self.assertGreater(b2.generation, b1.generation)
        finally: reg.close()

    def test_export_minimal_validation_rejects_extra_fields(self):
        b = self.r.register(ev()).contract_dict()
        self.assertTrue(validate_minimal_binding(b))
        bad = dict(b); bad["path"] = "/secret"
        self.assertFalse(validate_minimal_binding(bad))

if __name__ == "__main__": unittest.main()

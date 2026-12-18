import json, pathlib, sys, tempfile, unittest, uuid
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from exchange import contract, verify, backup

def binding(sid, coder, nc, uid, enabled=True, generation=1):
    return {"storage_id": sid, "coder_uuid": coder, "nc_uid": nc, "posix_uid": uid,
            "enabled": enabled, "generation": generation}

def evidence(candidate):
    ids = [o["binding"]["posix_uid"] for o in candidate["objects"]]
    return {
        "nas_export": {"status": "verified", "server": "192.168.1.201", "paths": [o["pv"]["spec"]["nfs"]["path"] for o in candidate["objects"]],
                       "root_squash": True, "uid_preserved": True, "clients": candidate["clients"]},
        "identity_probe": {"status": "verified", "uid_a": ids[0], "uid_b": ids[1], "own_read": True, "own_write": True,
                           "cross_read_denied": True, "cross_write_denied": True, "root_denied": True},
        "node_scope": {"status": "verified", "allowed_nodes": candidate["clients"], "other_nodes_denied": True},
        "network": {"status": "verified", "workspace_direct_111": "timeout", "workspace_direct_2049": "timeout", "policy_enforced": True},
        "quota": {"status": "verified", "limit_bytes": 1000000, "observed_limit": 1000000, "over_limit_error": "EDQUOT"},
        "full_disk": {"status": "verified", "write_error": "ENOSPC", "partial_absent": True},
        "backup_restore": {"status": "verified", "backup_digest": "a" * 64, "restore_digest": "a" * 64,
                           "wrong_person_denied": True, "overwrite_denied": True},
        "single_user_delete": {"status": "verified", "other_user_delete_denied": True},
    }

class Tests(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="exchange-test-"))
        self.bindings = [binding("a" * 32, str(uuid.uuid4()), "nc-a", 64001),
                         binding("b" * 32, str(uuid.uuid4()), "nc-b", 64002)]
        self.args = dict(server="192.168.1.201", export_root="/exports/exchange/%s" % "{id}", clients=["lab-t4-01", "lab-t4-02"])
    def tearDown(self):
        import shutil; shutil.rmtree(self.root, ignore_errors=True)
    def cand(self, **kw):
        return contract.candidate(self.bindings, server="192.168.1.201", export_root="/exports/exchange",
                                  namespace="coder-exchange", clients=["lab-t4-01", "lab-t4-02"], storage="1Gi", enable=kw.get("enable", True))
    def test_static_retain_single_export_default_disabled_and_verified_gate(self):
        c = self.cand(enable=False)
        self.assertFalse(c["enabled"])
        for o in c["objects"]:
            pv = o["pv"]
            self.assertEqual(pv["spec"]["persistentVolumeReclaimPolicy"], "Retain")
            self.assertEqual(pv["spec"]["storageClassName"], "")
            self.assertEqual(pv["spec"]["claimRef"]["name"], pv["metadata"]["name"])
            self.assertEqual(pv["spec"]["nfs"]["path"], "/exports/exchange/" + o["binding"]["storage_id"])
            self.assertNotIn("/nas", pv["spec"]["nfs"]["path"])
            self.assertEqual(o["pvc"]["metadata"]["namespace"], "coder-u-" + o["binding"]["coder_uuid"])
            self.assertEqual(pv["spec"]["claimRef"]["namespace"], "coder-u-" + o["binding"]["coder_uuid"])
        self.assertEqual(verify.verify(c, evidence(self.cand()))["publishable"], False)
        c = self.cand()
        result = verify.verify(c, evidence(c))
        self.assertTrue(result["publishable"])
        self.assertTrue(all(result["checks"][k] == "verified" for k in verify.REQUIRED))
        missing = evidence(c); missing.pop("quota")
        result = verify.verify(c, missing)
        self.assertFalse(result["publishable"]); self.assertEqual(result["checks"]["quota"], "unverified")
        failed = evidence(c); failed["network"] = {"status": "failed"}
        self.assertFalse(verify.verify(c, failed)["publishable"])
        unv = evidence(c); unv["network"]["status"] = "unverified"
        self.assertFalse(verify.verify(c, unv)["publishable"])
        claimed = json.loads(json.dumps(c)); claimed["objects"][0]["pvc"]["spec"]["volumeName"] = "unrelated"
        self.assertFalse(verify.verify(claimed, evidence(c))["publishable"])
        for key, bad in (("quota", {"status": "verified", "limit_bytes": 100, "observed_limit": 99, "over_limit_error": "EDQUOT"}),
                         ("full_disk", {"status": "verified", "write_error": "EIO", "partial_absent": False})):
            bad_evidence = evidence(c); bad_evidence[key] = bad
            self.assertFalse(verify.verify(c, bad_evidence)["publishable"])
            self.assertNotEqual(verify.verify(c, bad_evidence)["checks"][key], "verified")
    def test_uid_merge_root_and_wrong_export_rejected(self):
        merged = [self.bindings[0], binding("b" * 32, str(uuid.uuid4()), "nc-c", 64001)]
        with self.assertRaises(contract.ExchangeError):
            contract.candidate(merged, "192.168.1.201", "/exports/exchange", "coder-exchange", ["lab-t4-01"])
        root = [binding("c" * 32, str(uuid.uuid4()), "nc-c", 0)]
        with self.assertRaises(contract.ExchangeError):
            contract.candidate(root, "192.168.1.201", "/exports/exchange", "coder-exchange", ["lab-t4-01"])
        no = [binding("d" * 32, str(uuid.uuid4()), "nc-d", 99)]
        with self.assertRaises(contract.ExchangeError):
            contract.candidate(no, "192.168.1.201", "/exports/exchange", "coder-exchange", ["lab-t4-01"])
        with self.assertRaises(contract.ExchangeError):
            contract.validate_export("192.168.1.201", "/nas/" + "a" * 32, "/nas", ["lab-t4-01"], "root_squash", "a" * 32)
        with self.assertRaises(contract.ExchangeError):
            contract.validate_export("192.168.1.201", "/exports/exchange", "/exports/exchange", ["lab-t4-01"], "root_squash", "a" * 32)
        with self.assertRaises(contract.ExchangeError):
            contract.validate_export("192.168.1.201", "/exports/exchange/" + "a" * 32, "/exports/exchange", ["lab-t4-01"], "all_squash", "a" * 32)
    def test_backup_restore_digest_wrong_person_overwrite_delete(self):
        source = self.root / "source"; source.mkdir(); (source / "中文").mkdir(); (source / "中文/数据.csv").write_bytes(b"exchange-data")
        vault = backup.Vault(self.root / "vault")
        b = self.bindings[0]
        result = vault.backup(b, source, "s1")
        self.assertEqual(result["files"], 1)
        import shutil; shutil.rmtree(source)
        target = self.root / "restored"
        result = vault.restore(b, "s1", target)
        self.assertEqual((target / "中文/数据.csv").read_bytes(), b"exchange-data")
        with self.assertRaises(backup.ExchangeError):
            vault.restore(self.bindings[1], "s1", self.root / "wrong")
        with self.assertRaises(backup.ExchangeError):
            vault.restore(b, "s1", target)
        with self.assertRaises(backup.ExchangeError):
            vault.delete(self.bindings[1], "s1")
        vault.delete(b, "s1")
        self.assertFalse((self.root / "vault" / b["storage_id"] / "s1").exists())
        # User file with the archive metadata name must survive metadata separation.
        source2 = self.root / "source2"; source2.mkdir(); (source2 / "backup-manifest.json").write_bytes(b"user-file")
        vault.backup(b, source2, "s2"); second = self.root / "restore2"
        vault.restore(b, "s2", second)
        self.assertEqual((second / "backup-manifest.json").read_bytes(), b"user-file")
        # Two distinct snapshots remain independently restorable.
        first = self.root / "restore1"; vault.restore(b, "s2", first)
        self.assertEqual((first / "backup-manifest.json").read_bytes(), b"user-file")


    def test_restore_rejects_incomplete_duplicate_missing_extra_and_empty_marker(self):
        source = self.root / "s"; source.mkdir(); (source / "a.txt").write_bytes(b"one")
        vault = backup.Vault(self.root / "v"); b = self.bindings[0]
        saved = vault.backup(b, source, "snap")
        meta = pathlib.Path(saved["manifest"]); original = meta.read_text()
        m = json.loads(original); del m["files"]; meta.write_text(json.dumps(m))
        with self.assertRaises(backup.ExchangeError): vault.restore(b, "snap", self.root / "r1")
        self.assertFalse((self.root / "r1").exists())
        m = json.loads(original); m["files"].append(dict(m["files"][0])); meta.write_text(json.dumps(m))
        with self.assertRaises(backup.ExchangeError): vault.restore(b, "snap", self.root / "r2")
        m = json.loads(original); m["files"] = []; m["total_bytes"] = 0; meta.write_text(json.dumps(m))
        with self.assertRaises(backup.ExchangeError): vault.restore(b, "snap", self.root / "r3")
        (pathlib.Path(saved["snapshot"]) / "extra.txt").write_bytes(b"extra")
        meta.write_text(original)
        with self.assertRaises(backup.ExchangeError): vault.restore(b, "snap", self.root / "r4")
        empty = self.root / "empty"; empty.mkdir(); b2 = self.bindings[1]
        vault.backup(b2, empty, "emptysnap")
        vault.restore(b2, "emptysnap", self.root / "empty-restore")
        self.assertTrue((self.root / "empty-restore").is_dir())
    def test_verifier_malformed_candidate_and_missing_objects_are_blocked(self):
        c = self.cand()
        for bad in ({"enabled": True, "objects": []}, {"enabled": True, "objects": [{"oops": 1}]},
                    {"schema": 1, "enabled": True, "objects": None}):
            result = verify.verify(bad, evidence(c))
            self.assertFalse(result["publishable"])
        broken = evidence(c); broken["identity_probe"].pop("uid_a")
        self.assertFalse(verify.verify(c, broken)["publishable"])
        self.assertFalse(verify.verify(c, {"identity_probe": []})["publishable"])

if __name__ == "__main__": unittest.main()

import json, os, pathlib, sys, tempfile, time, unittest
from unittest import mock
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from exchange_longhorn import contract, verify, vault as vault_mod, bootstrap, execution, stop_evidence

FIXTURES = json.loads((pathlib.Path(__file__).parent / "fixtures.json").read_text())

def observation(row):
    e = row["ready"]["exchange"]
    return {
        "observed": True, "source": "cluster", "dry_run": False,
        "namespace": row["namespace"], "claim": e["claim"],
        "pvc_uid": e["pvc_uid"], "volume_handle": e["volume_handle"],
        "pvc": {"uid": e["pvc_uid"], "phase": "Bound", "storageClassName": "lab-exchange-longhorn",
                "accessModes": ["ReadWriteMany"], "capacity": "10Gi"},
        "pv": {"claimRef": {"namespace": row["namespace"], "name": e["claim"], "uid": e["pvc_uid"]},
               "reclaimPolicy": "Retain", "storageClassName": "lab-exchange-longhorn",
               "csi": {"driver": "driver.longhorn.io", "volumeHandle": e["volume_handle"]}},
        "volume": {"name": e["volume_handle"], "robustness": "healthy",
                   "replicas": [{"node": "lab-t4-01", "healthy": True}, {"node": "lab-t4-02", "healthy": True}]},
        "storageClass": {"name": "lab-exchange-longhorn", "parameters": {"numberOfReplicas": "2",
                          "shareManagerNodeSelector": "lab.example/role:compute"}},
        "shareManager": {"node": "lab-t4-01", "ready": True},
        "bootstrap": {"verified": True, "source": "isolated-init-observation",
                      "storage_id": e["storage_id"], "coder_uuid": row["binding"]["coder_uuid"],
                      "pvc_uid": e["pvc_uid"], "volume_handle": e["volume_handle"],
                      "generation": row["binding"]["generation"],
                      "files": {"path": "files", "uid": row["binding"]["posix_uid"],
                                "gid": row["binding"]["posix_uid"], "mode": "0700", "exists": True},
                      "lost_found": {"path": "lost+found", "is_dir": True, "is_symlink": False},
                      "no_symlinks": True},
    }

def stop_state(binding, volume_root, row, phase="ready", state="stopped", **overrides):
    from datetime import datetime, timezone
    e = row["ready"]["exchange"]
    files = pathlib.Path(volume_root) / "files"
    data = {"schema": 1, "verified": True, "state": state, "collector": "coordinator",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            **{k: binding[k] for k in ("storage_id", "coder_uuid", "nc_uid", "posix_uid", "generation")},
            "namespace": "coder-u-" + binding["coder_uuid"], "phase": phase, "retained": phase == "revoked",
            "pvc_uid": e["pvc_uid"], "volume_handle": e["volume_handle"],
            "pvc": {"uid": e["pvc_uid"], "namespace": "coder-u-" + binding["coder_uuid"],
                    "name": "exchange-" + binding["storage_id"], "phase": "Bound",
                    "storageClassName": "lab-exchange-longhorn", "capacity_bytes": contract.CAPACITY},
            "pv": {"claimRef": {"namespace": "coder-u-" + binding["coder_uuid"],
                               "name": "exchange-" + binding["storage_id"], "uid": e["pvc_uid"]},
                   "reclaimPolicy": "Retain", "csi": {"driver": "driver.longhorn.io", "volumeHandle": e["volume_handle"]}},
            "volume": {"name": e["volume_handle"], "robustness": "healthy"},
            "workload": {"workspace_exists": False, "active_pods": [], "dav_retired": True,
                         "rebuild_blocked": True, "mounts": [], "orphan_writers": []},
            "source": {"path": str(files.resolve()), "mount_root": "files", "read_only": True,
                       "uid": binding["posix_uid"], "pvc_uid": e["pvc_uid"],
                       "volume_handle": e["volume_handle"], "readable": True}}
    data.update(overrides)
    return data

def anchor_for(binding, row, phase="ready"):
    e = row["ready"]["exchange"]
    return {"schema": 1, "source": "policy-ready" if phase == "ready" else "policy-retained",
            "phase": phase, "retained": phase == "revoked",
            **{k: binding[k] for k in ("storage_id", "coder_uuid", "nc_uid", "posix_uid", "generation")},
            "namespace": "coder-u-" + binding["coder_uuid"],
            "claim": "exchange-" + binding["storage_id"],
            "pvc_uid": e["pvc_uid"], "volume_handle": e["volume_handle"]}

class Tests(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="exchange-lh-"))
        self.key = os.urandom(32)
        self.binding = FIXTURES[0]["binding"]
    def tearDown(self):
        import shutil; shutil.rmtree(self.root, ignore_errors=True)
    def test_static_class_pvc_pending_and_real_observation_gate(self):
        c = contract.candidate(FIXTURES, enable=False)
        self.assertFalse(c["enabled"]); self.assertFalse(c["defaultEnabled"])
        sc = c["storageClass"]
        self.assertEqual(sc["provisioner"], "driver.longhorn.io")
        self.assertEqual(sc["reclaimPolicy"], "Retain")
        self.assertEqual(sc["parameters"]["numberOfReplicas"], "2")
        self.assertEqual(sc["parameters"]["shareManagerNodeSelector"], "lab.example/role:compute")
        o = c["objects"][0]; pvc = o["pvc"]
        self.assertEqual(pvc["metadata"]["name"], "exchange-" + FIXTURES[0]["binding"]["storage_id"])
        self.assertEqual(pvc["metadata"]["namespace"], FIXTURES[0]["namespace"])
        self.assertEqual(pvc["spec"]["accessModes"], ["ReadWriteMany"])
        self.assertEqual(pvc["spec"]["resources"]["requests"]["storage"], "10Gi")
        self.assertEqual(pvc["metadata"]["labels"]["lab.example/owner-id"], FIXTURES[0]["binding"]["coder_uuid"])
        self.assertEqual(pvc["metadata"]["annotations"]["lab.example/exchange-storage-id"], FIXTURES[0]["binding"]["storage_id"])
        self.assertEqual(o["pending"]["exchange"]["pvc_uid"], "")
        enabled = contract.candidate(FIXTURES, enable=True)
        ready = FIXTURES[0]["ready"]; obs = observation(FIXTURES[0])
        ok = verify.verify(enabled, ready, obs)
        self.assertTrue(ok["publishable"]); self.assertEqual(ok["ready"], ready)
        self.assertEqual(ok["policy_observation"], {
            "storage_id": FIXTURES[0]["binding"]["storage_id"],
            "coder_uuid": FIXTURES[0]["binding"]["coder_uuid"],
            "namespace": FIXTURES[0]["namespace"], "claim": ready["exchange"]["claim"],
            "posix_uid": FIXTURES[0]["binding"]["posix_uid"], "capacity_bytes": contract.CAPACITY,
            "generation": FIXTURES[0]["binding"]["generation"],
            "pvc_uid": ready["exchange"]["pvc_uid"], "volume_handle": ready["exchange"]["volume_handle"]})
        # pending-only rows generate candidates without future ready/revoked fields
        pending_rows = [{k: r[k] for k in ("binding", "namespace", "pending")} for r in FIXTURES]
        pending_c = contract.candidate(pending_rows, True)
        self.assertEqual(pending_c["objects"][0]["pending"], FIXTURES[0]["pending"])
        self.assertEqual(pending_c["objects"][0]["binding"]["enabled"], True)
        compute = {"lab-t4-01", "lab-t4-02", "gpu-only"}
        storage = compute - {"gpu-only"}
        separate = json.loads(json.dumps(obs))
        separate["shareManager"]["node"] = "gpu-only"
        targets = dict(compute_nodes=compute, storage_nodes=storage)
        self.assertTrue(verify.verify(pending_c, ready, separate, **targets)["publishable"])
        separate["volume"]["replicas"][1]["node"] = "gpu-only"
        self.assertFalse(verify.verify(pending_c, ready, separate, **targets)["publishable"])
        ours = verify.verify(pending_c, ready, obs)
        self.assertTrue(ours["publishable"])
        bad_ready = json.loads(json.dumps(ready)); bad_ready["exchange"]["generation"] = 2
        self.assertFalse(verify.verify(enabled, bad_ready, obs)["publishable"])
        disabled = json.loads(json.dumps(enabled)); disabled["objects"][0]["binding"]["enabled"] = False
        self.assertFalse(verify.verify(disabled, ready, obs)["publishable"])
        wrong = json.loads(json.dumps(obs)); wrong["claim"] = "exchange-" + "f" * 32
        self.assertFalse(verify.verify(enabled, ready, wrong)["publishable"])
        self.assertFalse(verify.verify(enabled, FIXTURES[1]["ready"], obs)["publishable"])
        self.assertFalse(verify.verify(c, ready, obs)["publishable"])
        self.assertFalse(verify.verify(enabled, ready, {})["publishable"])
        bad = json.loads(json.dumps(obs)); bad["dry_run"] = True
        self.assertFalse(verify.verify(enabled, ready, bad)["publishable"])
        bad = json.loads(json.dumps(obs)); bad["volume"]["replicas"][1]["node"] = "lab-t4-01"
        self.assertFalse(verify.verify(enabled, ready, bad)["publishable"])
        bad = json.loads(json.dumps(obs)); bad["pv"]["csi"]["volumeHandle"] = "other"
        self.assertFalse(verify.verify(enabled, ready, bad)["publishable"])
        bad = json.loads(json.dumps(obs)); bad["namespace"] = "coder-exchange"
        self.assertFalse(verify.verify(enabled, ready, bad)["publishable"])
        bad = json.loads(json.dumps(obs)); bad["shareManager"]["node"] = "lab-control-01"
        self.assertFalse(verify.verify(enabled, ready, bad)["publishable"])
        self.assertFalse(verify.verify(enabled, FIXTURES[0]["pending"], obs)["publishable"])
    def test_encrypted_vault_two_days_manifest_name_wrong_person_history(self):
        source = self.root / "source"; (source / "嵌套/中文").mkdir(parents=True)
        (source / "嵌套/中文/数据.csv").write_bytes(b"v1")
        (source / "backup-manifest.json").write_bytes(b"user-file")
        v = vault_mod.Vault(self.root / "backup", self.key)
        v.backup(self.binding, source, "day1", "stopped")
        # no identity/user filename/content plaintext in the backup
        blob = b"".join(p.read_bytes() for p in (self.root / "backup").rglob("*") if p.is_file())
        self.assertNotIn(self.binding["nc_uid"].encode(), blob)
        self.assertNotIn(self.binding["coder_uuid"].encode(), blob)
        self.assertNotIn(b"backup-manifest.json", blob)
        (source / "嵌套/中文/数据.csv").write_bytes(b"v2")
        v.backup(self.binding, source, "day2", "stopped")
        for day, val in (("day1", b"v1"), ("day2", b"v2")):
            target = self.root / ("restore-" + day)
            v.restore(self.binding, day, target)
            self.assertEqual((target / "嵌套/中文/数据.csv").read_bytes(), val)
            self.assertEqual((target / "backup-manifest.json").read_bytes(), b"user-file")
        with self.assertRaises(contract.ExchangeError): v.restore(FIXTURES[1]["binding"], "day1", self.root / "wrong")
        with self.assertRaises(contract.ExchangeError): v.restore(self.binding, "day1", self.root / "restore-day1")
        # current disabled binding is not authorized
        with self.assertRaises(contract.ExchangeError): v.restore(FIXTURES[0]["revoked_binding"], "day1", self.root / "disabled")
        # generation history requires explicit+authorized
        newer = dict(self.binding); newer["generation"] = 2
        with self.assertRaises(contract.ExchangeError): v.restore(newer, "day1", self.root / "hist1")
        v.restore(newer, "day1", self.root / "hist2", explicit=True, authorized=True)
        self.assertEqual((self.root / "hist2/backup-manifest.json").read_bytes(), b"user-file")
        st = v.status(self.binding["storage_id"], now=time.time() + 31 * 3600)
        self.assertTrue(st["stale"]); self.assertFalse(st["verified"])
    def test_failure_wrong_key_missing_corrupt_reorder_incomplete_and_retention(self):
        source = self.root / "src"; source.mkdir(); (source / "a.bin").write_bytes(os.urandom(2 * 1024 * 1024))
        v = vault_mod.Vault(self.root / "v", self.key); v.backup(self.binding, source, "s1")
        bundle = self.root / "v" / self.binding["storage_id"] / "s1.bundle"
        # wrong key
        with self.assertRaises(contract.ExchangeError):
            vault_mod.Vault(self.root / "v", os.urandom(32)).restore(self.binding, "s1", self.root / "wrongkey")
        # missing chunk
        chunks = list((bundle / "chunks").glob("*.chunk")); (chunks[0]).unlink()
        with self.assertRaises(contract.ExchangeError): v.restore(self.binding, "s1", self.root / "missing")
        # restore old snapshot remains; remove corrupt/extra test bundle by creating fresh vault
        root2 = self.root / "v2"; v2 = vault_mod.Vault(root2, self.key); v2.backup(self.binding, source, "s1")
        b2 = root2 / self.binding["storage_id"] / "s1.bundle"; chunks = sorted((b2 / "chunks").glob("*.chunk"))
        self.assertGreaterEqual(len(chunks), 2)
        chunks[0].chmod(0o640)
        chunks[0].write_bytes(b"corrupt" + chunks[0].read_bytes()[7:])
        with self.assertRaises(contract.ExchangeError): v2.restore(self.binding, "s1", self.root / "corrupt")
        self.assertFalse((self.root / "corrupt").exists())
        # reordering chunk bytes fails digest/authentication
        v3 = vault_mod.Vault(self.root / "v3", self.key); v3.backup(self.binding, source, "s1")
        b3 = self.root / "v3" / self.binding["storage_id"] / "s1.bundle"; ch = sorted((b3 / "chunks").glob("*.chunk"))
        data = ch[0].read_bytes(); ch[0].chmod(0o640); ch[1].chmod(0o640); ch[0].write_bytes(ch[1].read_bytes()); ch[1].write_bytes(data)
        with self.assertRaises(contract.ExchangeError): v3.restore(self.binding, "s1", self.root / "reorder")
        # incomplete marker refuses backup
        (source / "in-progress.part").write_bytes(b"x")
        with self.assertRaises(contract.ExchangeError): v.backup(self.binding, source, "s2")
        (source / "in-progress.part").unlink()
        # write failure keeps old bundle and target hidden
        with mock.patch.object(vault_mod.os, "rename", side_effect=OSError("ENOSPC")):
            with self.assertRaises(OSError): v.backup(self.binding, source, "s3")
        self.assertTrue(bundle.is_dir())
        # retention keeps 14 and status stale when old
        for i in range(16): v.backup(self.binding, source, "r%02d" % i)
        self.assertEqual(len(list((self.root / "v" / self.binding["storage_id"]).glob("*.bundle"))), 14)


    def test_bootstrap_initialize_and_pod_plan(self):
        root = self.root / "vol"; (root / "lost+found").mkdir(parents=True)
        uid, gid = os.getuid(), os.getgid()
        os.chmod(root / "lost+found", 0o755)
        ev = bootstrap.initialize(root, uid, gid, enforce_process=True)
        self.assertTrue(ev["verified"]); self.assertEqual(ev["files"]["mode"], "0700")
        self.assertEqual(ev["lost_found"]["mode"], "0755")
        (root / "files" / "keep.txt").write_bytes(b"x"); os.chmod(root / "files/keep.txt", 0o644)
        bootstrap.initialize(root, uid, gid, enforce_process=True)
        self.assertEqual(os.stat(root / "files/keep.txt").st_mode & 0o777, 0o644)
        with self.assertRaises(contract.ExchangeError): bootstrap.initialize(root, uid + 1, gid, enforce_process=False)
        os.chmod(root / "files", 0o755)
        with self.assertRaises(contract.ExchangeError): bootstrap.initialize(root, uid, gid, enforce_process=True)
        os.chmod(root / "files", 0o700); (root / "extra").write_bytes(b"x")
        with self.assertRaises(contract.ExchangeError): bootstrap.initialize(root, uid, gid, enforce_process=True)
        os.unlink(root / "extra")
        # Pod plan requires pending candidate, real observation, non-root UID and root mount.
        c = contract.candidate(FIXTURES, True); row = FIXTURES[0]; obs = observation(row)
        image = "lab.local/lab-exchange-bootstrap@sha256:" + "a" * 64
        plan = bootstrap.pod_plan(row, c, obs, image)
        pod = plan["pod"]
        self.assertEqual(pod["spec"]["securityContext"]["runAsUser"], 31011)
        self.assertTrue(pod["spec"]["securityContext"]["runAsNonRoot"])
        self.assertEqual(pod["spec"]["containers"][0]["volumeMounts"][0]["mountPath"], "/bootstrap")
        self.assertFalse(pod["spec"]["automountServiceAccountToken"])
        self.assertFalse(pod["spec"]["enableServiceLinks"])
        self.assertEqual(pod["spec"]["nodeSelector"], {"lab.example/role": "compute"})
        self.assertNotIn("nodeName", pod["spec"])
        self.assertEqual(pod["metadata"]["labels"]["lab.example/owner-id"], row["binding"]["coder_uuid"])
        self.assertEqual(pod["spec"]["containers"][0]["resources"]["requests"],
                         {"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "64Mi"})
        self.assertEqual(pod["spec"]["containers"][0]["resources"]["limits"],
                         {"cpu": "250m", "memory": "256Mi", "ephemeral-storage": "128Mi"})
        self.assertEqual(len(pod["spec"]["containers"][0]["args"]), 8)
        self.assertNotIn("command", pod["spec"]["containers"][0])
        self.assertEqual(pod["spec"]["volumes"][0]["persistentVolumeClaim"]["claimName"], "exchange-" + "1" * 32)
        self.assertNotIn("publishable", plan["expected"])
        self.assertNotIn("ready", plan["expected"])
        self.assertNotIn("policy_observation", plan["expected"])
        wrong = json.loads(json.dumps(row))
        def replace_uid(o):
            if isinstance(o, dict):
                for k, v in list(o.items()):
                    if k == "posix_uid": o[k] = 32000
                    else: replace_uid(v)
            elif isinstance(o, list):
                for v in o: replace_uid(v)
        replace_uid(wrong)
        with self.assertRaises(contract.ExchangeError): bootstrap.pod_plan(wrong, c, obs, image)
        with self.assertRaises(contract.ExchangeError): bootstrap.pod_plan(row, c, obs)
        with self.assertRaises(contract.ExchangeError): bootstrap.pod_plan(row, c, obs, "lab.local/lab-exchange-bootstrap:latest")
        with self.assertRaises(contract.ExchangeError): bootstrap.pod_plan(row, contract.candidate(FIXTURES, False), obs, image)
        badpod = json.loads(json.dumps(plan["pod"])); badpod["spec"]["nodeSelector"] = {"lab.example/role": "control"}
        with self.assertRaises(contract.ExchangeError): bootstrap.validate_pod_plan({"pod": badpod})
        badpod = json.loads(json.dumps(plan["pod"])); badpod["spec"]["containers"][0]["command"] = ["sh"]
        with self.assertRaises(contract.ExchangeError): bootstrap.validate_pod_plan({"pod": badpod})
        for field, value in (("cpu", "50m"), ("memory", "64Mi")):
            low = json.loads(json.dumps(plan["pod"])); low["spec"]["containers"][0]["resources"]["requests"][field] = value
            with self.assertRaises(contract.ExchangeError): bootstrap.validate_pod_plan({"pod": low})
        high = json.loads(json.dumps(plan["pod"])); high["spec"]["containers"][0]["resources"]["limits"]["cpu"] = "500m"
        with self.assertRaises(contract.ExchangeError): bootstrap.validate_pod_plan({"pod": high})
        # The image entrypoint and the tested initialization implementation are the same code.
        env = os.environ.copy(); env["LAB_EXCHANGE_BOOTSTRAP_OFFLINE"] = "1"; env["LAB_EXCHANGE_BOOTSTRAP_ROOT"] = str(self.root / "entry-root")
        eroot = self.root / "entry-root"; (eroot / "lost+found").mkdir(parents=True)
        import subprocess
        out = subprocess.check_output([sys.executable, "-IB", str(pathlib.Path(__file__).resolve().parents[1] / "bootstrap_entry.py"),
                                       str(os.getuid()), str(os.getgid()), "1" * 32, "exchange-" + "1" * 32,
                                       "00000000-0000-4000-8000-000000000001", "pvc-uid", "handle", "1"], env=env)
        evidence = json.loads(out); self.assertTrue(evidence["verified"])
        self.assertEqual((os.stat(eroot / "files").st_mode & 0o777), 0o700)
        no_boot = json.loads(json.dumps(obs)); del no_boot["bootstrap"]
        self.assertFalse(verify.verify(c, row["ready"], no_boot)["publishable"])
        bad = json.loads(json.dumps(obs)); bad["bootstrap"]["files"]["uid"] = 4
        self.assertFalse(verify.verify(c, row["ready"], bad)["publishable"])
    def test_backup_execution_restricted_key_state_and_isolated_restore(self):
        binding = self.binding
        volume = self.root / "volume"; (volume / "files").mkdir(parents=True); (volume / "other").write_bytes(b"no")
        (volume / "files/a.txt").write_bytes(b"content")
        key_file = self.root / "key"; key_file.write_bytes(self.key); os.chmod(key_file, 0o600)
        state = stop_state(binding, volume, FIXTURES[0])
        anchor = anchor_for(binding, FIXTURES[0])
        with self.assertRaises(contract.ExchangeError):
            execution.backup_once(binding, volume, "s1", self.root / "bk", key_file, state, enabled=False, anchor=anchor)
        result = execution.backup_once(binding, volume, "s1", self.root / "bk", key_file, state, enabled=True, anchor=anchor)
        self.assertTrue(result["verified"])
        with self.assertRaises(contract.ExchangeError):
            execution.backup_once(binding, volume, "s2", self.root / "bk", key_file, {"verified": False, "state": "stopped"}, enabled=True, anchor=anchor)
        for bad_state in ({"verified": True, "state": "stopped", "collector": "coordinator"},
                          {**state, "collector": "student"}, {**state, "generation": 99},
                          {**state, "storage_id": "f" * 32}):
            with self.assertRaises(contract.ExchangeError):
                execution.backup_once(binding, volume, "sbad", self.root / "bk", key_file, bad_state, enabled=True, anchor=anchor)
        os.chmod(key_file, 0o644)
        with self.assertRaises(contract.ExchangeError):
            execution.backup_once(binding, volume, "s3", self.root / "bk", key_file, state, enabled=True, anchor=anchor)
        with self.assertRaises(contract.ExchangeError):
            execution.backup_once(binding, volume, "s3", self.root / "bk", self.root / "missing.key", state, enabled=True, anchor=anchor)
        target_inside = volume / "restore"
        with self.assertRaises(contract.ExchangeError):
            execution.restore_isolated(binding, "s1", self.root / "bk", key_file, target_inside, volume, anchor=anchor)
        os.chmod(key_file, 0o600)
        target = self.root / "isolated-restore"
        result = execution.restore_isolated(binding, "s1", self.root / "bk", key_file, target, volume, anchor=anchor)
        self.assertTrue(result["verified"])
        self.assertEqual((target / "a.txt").read_bytes(), b"content")
        self.assertFalse((volume / "restore").exists())


    def test_service_entry_two_auto_snapshots_same_target_key(self):
        binding = self.binding
        volume = self.root / "volume"; (volume / "files").mkdir(parents=True)
        key_file = self.root / "key"; key_file.write_bytes(self.key); os.chmod(key_file, 0o600)
        state = stop_state(binding, volume, FIXTURES[0])
        anchor = anchor_for(binding, FIXTURES[0])
        bp = self.root / "binding.json"; bp.write_text(json.dumps(binding))
        sp = self.root / "state.json"; sp.write_text(json.dumps(state))
        ap = self.root / "anchor.json"; ap.write_text(json.dumps(anchor))
        entry = pathlib.Path(__file__).resolve().parents[1] / "schedule/backup_entry.py"
        env = os.environ.copy(); env.update({"LAB_EXCHANGE_BACKUP_ENABLED": "true", "LAB_EXCHANGE_BINDING": str(bp),
            "LAB_EXCHANGE_VOLUME_ROOT": str(volume), "LAB_EXCHANGE_BACKUP_ROOT": str(self.root / "bk"),
            "LAB_EXCHANGE_KEY_FILE": str(key_file), "LAB_EXCHANGE_STATE_FILE": str(sp),
            "LAB_EXCHANGE_ANCHOR_FILE": str(ap)})
        import subprocess
        ids = []
        for val in (b"first", b"second"):
            (volume / "files/input.txt").write_bytes(val)
            out = subprocess.check_output([sys.executable, str(entry)], env=env)
            data = json.loads(out); self.assertTrue(data["executed"]); ids.append(data["snapshot"])
        self.assertEqual(len(set(ids)), 2)
        for snapshot, val in zip(ids, (b"first", b"second")):
            target = self.root / ("restore-" + snapshot); execution.restore_isolated(binding, snapshot, self.root / "bk", key_file, target, volume, anchor=anchor)
            self.assertEqual((target / "input.txt").read_bytes(), val)
        env["LAB_EXCHANGE_BACKUP_ENABLED"] = "false"
        try:
            subprocess.run([sys.executable, str(entry)], env=env, check=True, capture_output=True)
            self.fail("disabled entry must exit nonzero")
        except subprocess.CalledProcessError as exc:
            self.assertNotEqual(exc.returncode, 0)
        bad = stop_state(binding, volume, FIXTURES[0]); bad["workload"]["workspace_exists"] = True
        sp.write_text(json.dumps(bad)); env["LAB_EXCHANGE_BACKUP_ENABLED"] = "true"
        proc = subprocess.run([sys.executable, str(entry)], env=env, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 4); skipped = json.loads(proc.stdout)
        self.assertEqual(skipped["status"], "skipped"); self.assertTrue(skipped["alert"])


    def test_stop_evidence_blocks_unsafe_observations_and_retry_revoked(self):
        binding = self.binding
        volume = self.root / "volume"; (volume / "files").mkdir(parents=True)
        (volume / "files/a.txt").write_bytes(b"delta")
        row = FIXTURES[0]
        base = stop_state(binding, volume, row)
        anchor = anchor_for(binding, row)
        stop_evidence.validate(base, binding, volume / "files", anchor)
        from datetime import datetime, timezone, timedelta
        mutations = [
            ("workspace", {"workload": {**base["workload"], "workspace_exists": True}}),
            ("active_pods", {"workload": {**base["workload"], "active_pods": ["work"]}}),
            ("dav", {"workload": {**base["workload"], "dav_retired": False}}),
            ("rebuild", {"workload": {**base["workload"], "rebuild_blocked": False}}),
            ("orphan", {"workload": {**base["workload"], "orphan_writers": ["pulse"]}}),
            ("writable_mount", {"workload": {**base["workload"], "mounts": [{"read_only": False, "mount_root": "files", "pvc_uid": base["pvc_uid"], "volume_handle": base["volume_handle"]}]}}),
            ("stale", {"observed_at": (datetime.now(timezone.utc) - timedelta(seconds=301)).isoformat()}),
            ("future", {"observed_at": (datetime.now(timezone.utc) + timedelta(seconds=120)).isoformat()}),
            ("readonly", {"source": {**base["source"], "read_only": False}}),
            ("root", {"source": {**base["source"], "mount_root": "volume-root"}}),
            ("source_uid", {"source": {**base["source"], "uid": 4}}),
            ("unreadable", {"source": {**base["source"], "readable": False}}),
            ("volume_swap", {"pv": {**base["pv"], "csi": {**base["pv"]["csi"], "volumeHandle": "other"}}}),
            ("pvc_swap", {"pvc": {**base["pvc"], "uid": "other"}}),
            ("revoked_while_enabled", {"phase": "revoked"}),
        ]
        for name, patch in mutations:
            bad = json.loads(json.dumps(base)); bad.update(patch)
            with self.assertRaises(stop_evidence.StopEvidenceError, msg=name):
                stop_evidence.validate(bad, binding, volume / "files", anchor)
        # a workspace/DAV observation skips; a later stopped observation can be retried
        key = self.root / "key"; key.write_bytes(self.key); os.chmod(key, 0o600)
        skipped = json.loads(json.dumps(base)); skipped["workload"]["workspace_exists"] = True
        with self.assertRaises(stop_evidence.StopEvidenceError):
            execution.backup_once(binding, volume, "skip", self.root / "bk", key, skipped, enabled=True, anchor=anchor)
        self.assertTrue(execution.validate_single_account_config({
            "enabled": False, "binding": binding, "backup_root": "/tmp/backup", "key_file": "/run/key",
            "volume_root": "/tmp/volume", "state_file": "/run/state.json", "anchor_file": "/run/anchor.json"})["enabled"] is False)
        self.assertTrue(execution.validate_single_account_config({
            "enabled": False, "binding": binding, "backup_root": "/tmp/backup", "key_file": "/run/key",
            "volume_root": "/tmp/volume", "state_file": "/run/state.json", "anchor_file": "/run/anchor.json"})["enabled"] is False)
        # read permission failure is explicit, never a successful backup
        (volume / "files/a.txt").chmod(0)
        with self.assertRaises(stop_evidence.StopEvidenceError):
            execution.backup_once(binding, volume, "perm", self.root / "bk", key, base, enabled=True, anchor=anchor)
        (volume / "files/a.txt").chmod(0o600)
        # retry after a stopped observation works; two snapshots restore separately
        first = execution.backup_once(binding, volume, None, self.root / "bk", key, base, enabled=True, anchor=anchor)["snapshot"]
        (volume / "files/a.txt").write_bytes(b"second")
        second = execution.backup_once(binding, volume, None, self.root / "bk", key, base, enabled=True, anchor=anchor)["snapshot"]
        self.assertNotEqual(first, second)
        for snap, val in ((first, b"delta"), (second, b"second")):
            target = self.root / ("restore-" + snap)
            execution.restore_isolated(binding, snap, self.root / "bk", key, target, volume, anchor=anchor)
            self.assertEqual((target / "a.txt").read_bytes(), val)
        # revoked but retained volume can be backed up; current disabled restore remains refused
        revoked = dict(binding); revoked["enabled"] = False
        rev_state = stop_state(revoked, volume, row, phase="revoked")
        rev_anchor = anchor_for(revoked, row, "revoked")
        result = execution.backup_once(revoked, volume, None, self.root / "bk", key, rev_state, enabled=True, anchor=rev_anchor)
        self.assertTrue(result["verified"])
        with self.assertRaises(contract.ExchangeError):
            execution.restore_isolated(revoked, result["snapshot"], self.root / "bk", key, self.root / "rev-restore", volume, anchor=rev_anchor)
        execution.restore_isolated(revoked, result["snapshot"], self.root / "bk", key, self.root / "rev-ok", volume,
                                   explicit=True, authorized=True, anchor=rev_anchor)
        self.assertEqual((self.root / "rev-ok/a.txt").read_bytes(), b"second")
        # 30h alert reports last success and escalates on no recent success
        status = execution.backup_status(self.root / "bk", binding["storage_id"], key)
        self.assertFalse(status["alert"]); self.assertTrue(status["last_success_at"])
        import time
        late = execution.backup_status(self.root / "bk", binding["storage_id"], key, now=time.time() + 31 * 3600)
        self.assertTrue(late["alert"])


    def test_independent_anchor_blocks_synchronized_volume_replacement(self):
        binding = self.binding; row = FIXTURES[0]
        volume = self.root / "volume"; (volume / "files").mkdir(parents=True)
        obs = stop_state(binding, volume, row); anchor = anchor_for(binding, row)
        stop_evidence.validate(obs, binding, volume / "files", anchor)
        with self.assertRaises(stop_evidence.StopEvidenceError):
            stop_evidence.validate(obs, binding, volume / "files")
        # Same-name volume swapped everywhere in the observation, while the independent anchor stays.
        replaced = json.loads(json.dumps(obs).replace("000000000065", "000000000099"))
        with self.assertRaises(stop_evidence.StopEvidenceError):
            stop_evidence.validate(replaced, binding, volume / "files", anchor)
        wrong_anchor = json.loads(json.dumps(anchor)); wrong_anchor["pvc_uid"] = "00000000-0000-0000-0000-000000000099"
        with self.assertRaises(stop_evidence.StopEvidenceError):
            stop_evidence.validate(obs, binding, volume / "files", wrong_anchor)
        # The independent anchor is trusted caller input; swapping only the observation is refused.

if __name__ == "__main__": unittest.main()

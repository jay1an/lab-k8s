import hashlib, io, json, os, pathlib, subprocess, sys, tarfile, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import oci, runtime, executors

def archive(home, arch="amd64", symlink=False, entries=None):
    layer = io.BytesIO()
    with tarfile.open(fileobj=layer, mode="w") as tf:
        if entries is None:
            info = tarfile.TarInfo("etc/hello"); data = b"hello"; info.size = len(data); tf.addfile(info, io.BytesIO(data))
            if symlink:
                li = tarfile.TarInfo("etc/link"); li.type = tarfile.SYMTYPE; li.linkname = "../../outside"; tf.addfile(li)
        else:
            for name, kind, value in entries:
                info = tarfile.TarInfo(name)
                if kind == "file":
                    info.size = len(value); tf.addfile(info, io.BytesIO(value))
                elif kind == "symlink":
                    info.type = tarfile.SYMTYPE; info.linkname = value; tf.addfile(info)
                elif kind == "hardlink":
                    info.type = tarfile.LNKTYPE; info.linkname = value; tf.addfile(info)
                elif kind == "dir":
                    info.type = tarfile.DIRTYPE; tf.addfile(info)
                elif kind == "device":
                    info.type = tarfile.CHRTYPE; info.devmajor = 1; info.devminor = 1; tf.addfile(info)
    layer_raw = layer.getvalue(); layer_digest = "sha256:" + hashlib.sha256(layer_raw).hexdigest()
    config_raw = json.dumps({"architecture": arch, "os": "linux", "rootfs": {"type": "layers", "diff_ids": [layer_digest]}}, separators=(",", ":")).encode()
    config_digest = "sha256:" + hashlib.sha256(config_raw).hexdigest()
    manifest = {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
                "config": {"mediaType": "application/vnd.oci.image.config.v1+json", "digest": config_digest, "size": len(config_raw)},
                "layers": [{"mediaType": "application/vnd.oci.image.layer.v1.tar", "digest": layer_digest, "size": len(layer_raw)}]}
    manifest_raw = json.dumps(manifest, separators=(",", ":")).encode(); mdigest = "sha256:" + hashlib.sha256(manifest_raw).hexdigest()
    index = {"schemaVersion": 2, "manifests": [{"mediaType": "application/vnd.oci.image.manifest.v1+json", "digest": mdigest, "size": len(manifest_raw), "platform": {"os": "linux", "architecture": arch}}]}
    path = pathlib.Path(home) / ("image-%s.oci" % arch)
    with tarfile.open(path, mode="w") as tf:
        def add(name, data):
            info = tarfile.TarInfo(name); info.size = len(data); tf.addfile(info, io.BytesIO(data))
        add("oci-layout", b'{"imageLayoutVersion":"1.0.0"}')
        add("index.json", json.dumps(index).encode())
        add("blobs/sha256/" + config_digest[7:], config_raw)
        add("blobs/sha256/" + layer_digest[7:], layer_raw)
        add("blobs/sha256/" + mdigest[7:], manifest_raw)
    return path, mdigest

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.dir = pathlib.Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def test_oci_integrity_architecture_and_digest(self):
        path, digest = archive(self.dir)
        info = oci.verify_archive(path, digest)
        self.assertEqual(info["architecture"], "amd64"); self.assertEqual(info["os"], "linux")
        with self.assertRaises(oci.ImageError): oci.verify_archive(path, "sha256:" + "0" * 64)
        bad, bad_digest = archive(self.dir, "arm64")
        with self.assertRaises(oci.ImageError): oci.verify_archive(bad, bad_digest)
        link, link_digest = archive(self.dir, symlink=True)
        with self.assertRaises(oci.ImageError): oci.verify_archive(link, link_digest)
    def make_job(self, action, nodes=("lab-t4-01", "lab-t4-02"), digest="sha256:" + "1" * 64, expires=9999999999):
        job = {"id": "job-1", "action": action, "digest": digest, "pool": "cpu", "nodes": list(nodes), "expires_at": expires,
               "lease_id": "11111111-1111-4111-8111-111111111111", "jupyter": True}
        (self.dir / ("job-1.%s.json" % action)).write_text(json.dumps(job))
        return job
    def test_probe_prepare_partial_nodes_and_unverified(self):
        digest = "sha256:" + "1" * 64; jobdir = self.dir / "jobs"; jobdir.mkdir(); artifacts = self.dir / "artifacts"; artifacts.mkdir()
        path, mdigest = archive(self.dir); (artifacts / "job-1.oci").write_bytes(path.read_bytes()); digest = mdigest
        self.make_job("probe", digest=digest)
        (self.dir / "jobs/job-1.probe.json").write_text((self.dir / "job-1.probe.json").read_text())
        client = runtime.FileJobClient(self.dir / "jobs")
        req = {"action": "probe", "id": "job-1", "digest": digest, "pool": "cpu", "lease_id": "11111111-1111-4111-8111-111111111111"}
        spec = {"checks": {"shell": True, "python": True, "cuda": True}, "jupyter": True, "ok": True, "unverified": []}
        result = runtime.run_job(req, client, lambda i, d: artifacts / "job-1.oci", runtime.FakeExecutor(spec), ["lab-t4-01", "lab-t4-02"])
        self.assertTrue(result["ok"]); self.assertTrue(result["jupyter"])
        result = runtime.run_job(req, client, lambda i, d: artifacts / "job-1.oci", runtime.FakeExecutor({**spec, "unverified": ["cuda"]}), ["lab-t4-01", "lab-t4-02"])
        self.assertFalse(result["ok"]); self.assertIn("unverified", result["reason"])
        # prepare is only all-node ready; partial/unknown nodes are not ready
        self.make_job("prepare", digest=digest)
        (self.dir / "jobs/job-1.prepare.json").write_text((self.dir / "job-1.prepare.json").read_text())
        req = {"action": "prepare", "id": "job-1", "digest": digest, "pool": "cpu", "lease_id": "11111111-1111-4111-8111-111111111111"}
        result = runtime.run_job(req, client, lambda i, d: artifacts / "job-1.oci", runtime.FakeExecutor(), ["lab-t4-01", "lab-t4-02"])
        self.assertTrue(result["ok"]); self.assertEqual(result["image_ref"], "lab.local/personal@" + digest)
        result = runtime.run_job(req, client, lambda i, d: artifacts / "job-1.oci", runtime.FakeExecutor(), ["lab-t4-01"])
        self.assertFalse(result["ok"]); self.assertFalse(result.get("nodes"))
        # wrong lease and changed node set after job read are rejected
        result = runtime.run_job({**req, "lease_id": "22222222-2222-4222-8222-222222222222"}, client, lambda i,d: artifacts/"job-1.oci", runtime.FakeExecutor(), ["lab-t4-01", "lab-t4-02"])
        self.assertFalse(result["ok"])
        class ChangedClient(runtime.FileJobClient):
            def __init__(self, directory): super().__init__(directory); self.calls = 0
            def get(self, job_id, action, digest, lease_id=None):
                self.calls += 1
                j = super().get(job_id, action, digest, lease_id)
                if action == "prepare" and self.calls == 2: j.nodes = ["lab-t4-01"]
                return j
        changed = ChangedClient(self.dir / "jobs")
        result = runtime.run_job(req, changed, lambda i,d: artifacts/"job-1.oci", runtime.FakeExecutor(), ["lab-t4-01", "lab-t4-02"])
        self.assertFalse(result["ok"])
        class RevokedClient(runtime.FileJobClient):
            def __init__(self, directory): super().__init__(directory); self.calls = 0
            def get(self, job_id, action, digest, lease_id=None):
                self.calls += 1
                if action == "prepare" and self.calls >= 2: raise runtime.JobError("job revoked")
                return super().get(job_id, action, digest, lease_id)
        revoked = RevokedClient(self.dir / "jobs")
        result = runtime.run_job(req, revoked, lambda i,d: artifacts/"job-1.oci", runtime.FakeExecutor(), ["lab-t4-01", "lab-t4-02"])
        self.assertFalse(result["ok"])
        repeated = runtime.run_job(req, client, lambda i,d: artifacts/"job-1.oci", runtime.FakeExecutor(), ["lab-t4-01", "lab-t4-02"])
        self.assertTrue(repeated["ok"])
        # expired job/unknown node/tampered artifact digest
        self.make_job("probe", digest=digest, expires=1)
        (self.dir / "jobs/job-1.probe.json").write_text((self.dir / "job-1.probe.json").read_text())
        result = runtime.run_job({"action":"probe","id":"job-1","digest":digest,"pool":"cpu","lease_id":"11111111-1111-4111-8111-111111111111"}, client, lambda i,d: artifacts/"job-1.oci", runtime.FakeExecutor(spec), ["lab-t4-01"], now=100)
        self.assertFalse(result["ok"])
    def test_cli_protocol_only_json(self):
        digest = "sha256:" + "1" * 64; jobdir = self.dir / "jobs"; jobdir.mkdir(); artifacts = self.dir / "artifacts"; artifacts.mkdir()
        path, digest = archive(self.dir); (artifacts / "job-1.oci").write_bytes(path.read_bytes())
        self.make_job("probe", digest=digest)
        (jobdir / "job-1.probe.json").write_text((self.dir / "job-1.probe.json").read_text())
        probe = self.dir / "probe.json"; probe.write_text(json.dumps({"ok": True, "jupyter": False, "checks": {"shell": True}, "unverified": []}))
        env = os.environ.copy(); env.update({"LAB_R57_JOB_DIR": str(jobdir), "LAB_R57_ARTIFACT_DIR": str(artifacts),
            "LAB_R57_PROBE_RESULT": str(probe), "LAB_R57_ALLOWED_NODES": "lab-t4-01,lab-t4-02"})
        script = pathlib.Path(__file__).resolve().parent / "cli_test.py"
        proc = subprocess.run([str(script)], input=json.dumps({"action":"probe","id":"job-1","digest":digest,"pool":"cpu","lease_id":"11111111-1111-4111-8111-111111111111"}),
                              text=True, capture_output=True, env=env); self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout); self.assertTrue(data["ok"]); self.assertEqual(data["id"], "job-1")
        prod = pathlib.Path(__file__).resolve().parent / "r57-image-job"
        with_env = dict(env, LAB_R57_JOB_DIR=str(jobdir), LAB_R57_PROBE_RESULT=str(probe))
        fail = subprocess.run([str(prod)], input=json.dumps({"action":"probe","id":"job-1","digest":digest,"pool":"cpu","lease_id":"11111111-1111-4111-8111-111111111111"}),
                              text=True, capture_output=True, env={k:v for k,v in with_env.items() if k not in ("LAB_R57_W2_URL","LAB_R57_W3_URL","LAB_R57_W2_TOKEN_FILE","LAB_R57_W3_TOKEN_FILE")})
        self.assertNotEqual(fail.returncode, 0)


    def test_render_r57_cpu_gpu_contract(self):
        import subprocess
        tf = pathlib.Path(__file__).resolve().parents[2] / "coder-pilot/workspace/main.tf"
        script = pathlib.Path(__file__).resolve().parent / "render_r57.py"
        img = "registry.invalid/workspace@sha256:" + "a" * 64
        for name in ("cpu", "gpu"):
            proc = subprocess.run([sys.executable, str(script), "--template", str(tf), "--selected-image", img,
                                   "--template-name", name], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout); self.assertEqual(data["image_digest"], "sha256:" + "a" * 64)
        personal = "11111111-1111-4111-8111-111111111111"
        proc = subprocess.run([sys.executable, str(script), "--template", str(tf), "--selected-image", img,
                               "--template-name", "cpu", "--personal-id", personal], capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        pref = "lab.local/personal@sha256:" + "b" * 64
        proc = subprocess.run([sys.executable, str(script), "--template", str(tf), "--selected-image", img,
                               "--template-name", "gpu", "--personal-id", personal, "--helper-personal-id", personal,
                               "--helper-personal-ref", pref, "--helper-personal-jupyter", "true"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["jupyter"])


    def test_controlled_helpers_and_render_apply(self):
        import subprocess
        helper = self.dir / "helper.py"
        helper.write_text("#!/usr/bin/env python3\nimport json,sys\np=json.load(sys.stdin)\nif p['action']=='probe': print(json.dumps({'ok':True,'checks':{'shell':True},'jupyter':True,'unverified':[]}))\nelse: print(json.dumps({'ok': True, 'nodes':p['nodes']}))\n")
        helper.chmod(0o755)
        helper2 = self.dir / "helper2.py"; helper2.write_text(helper.read_text()); helper2.chmod(0o755)
        ex = executors.ControlledExecutor(str(helper), {"lab-t4-01": str(helper), "lab-t4-02": str(helper2)}, ["lab-t4-01", "lab-t4-02"])
        artifact, adigest = archive(self.dir)
        job = runtime.Job("job-x", "probe", adigest, "cpu", ["lab-t4-01"], 9999999999, "11111111-1111-4111-8111-111111111111", True)
        out = ex.probe("lab.local/personal@" + adigest, {"expected_uid": 1000}, artifact=artifact, job=job)
        self.assertTrue(out["ok"]); self.assertTrue(out["jupyter"])
        pjob = runtime.Job("job-y", "prepare", adigest, "cpu", ["lab-t4-01", "lab-t4-02"], 9999999999, "11111111-1111-4111-8111-111111111111", True)
        self.assertEqual(ex.prepare("lab.local/personal@" + adigest, adigest, ["lab-t4-01", "lab-t4-02"], artifact=artifact, job=pjob), ["lab-t4-01", "lab-t4-02"])
        with self.assertRaises(runtime.JobError):
            executors.ControlledExecutor(str(helper), {"lab-t4-01": str(helper), "lab-t4-02": str(helper)}, ["lab-t4-01", "lab-t4-02"]).prepare("x", adigest, ["lab-t4-01", "lab-t4-02"], artifact=artifact, job=pjob)
        tf = pathlib.Path(__file__).resolve().parents[2] / "coder-pilot/workspace/main.tf"
        env_template = pathlib.Path(__file__).resolve().parents[2] / "workspace-images/student-env/integration/template-env.tf"
        copy = self.dir / "main.tf"; copy.write_text(tf.read_text() + "\n# R50-R54 sentinel\n# lab_env_digest_hex = element(split(\"@sha256:\", local.workspace_image), 1)\n              test \"$LAB_ENV_IMAGE_DIGEST\" = sha256:" + "a"*64 + "\n")
        out_path = self.dir / "rendered.tf"; env_out = self.dir / "env.tf"
        script = pathlib.Path(__file__).resolve().parent / "render_r57.py"
        proc = subprocess.run([sys.executable, str(script), "--template", str(copy), "--template-env", str(env_template),
                               "--selected-image", "registry.invalid/base@sha256:" + "a"*64, "--template-name", "cpu",
                               "--output", str(out_path), "--output-env", str(env_out)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rendered = out_path.read_text(); self.assertIn("R50-R54 sentinel", rendered)
        self.assertIn("LAB_ENV_PERSONAL_IMAGE_ID", rendered); self.assertIn("local.effective_image", rendered)
        self.assertIn("local.effective_image", env_out.read_text())
        self.assertTrue(json.loads(proc.stdout)["template_env_effective_digest"])


    def test_installed_helpers_validate_job_lease_and_bad_digest(self):
        import http.server, socketserver, threading, subprocess
        artifact, digest = archive(self.dir)
        job = {"id": "job-h", "action": "probe", "digest": digest, "pool": "cpu", "nodes": ["lab-t4-01", "lab-t4-02"],
               "expires_at": 9999999999, "lease_id": "11111111-1111-4111-8111-111111111111", "jupyter": True}
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                if not self.path.startswith("/internal/r57/jobs/job-h?") or self.headers.get("Authorization") != "Bearer test-token":
                    self.send_response(403); self.end_headers(); return
                data=json.dumps(job).encode(); self.send_response(200); self.send_header("Content-Type","application/json"); self.end_headers(); self.wfile.write(data)
        srv=socketserver.TCPServer(("127.0.0.1",0),H); th=threading.Thread(target=srv.serve_forever,daemon=True); th.start()
        try:
            token=self.dir/"token"; token.write_text("test-token")
            crictl=self.dir/"fake-crictl"; crictl.write_text("#!/usr/bin/env python3\nimport os,json,sys\nprint(json.dumps({'status':{'repoDigests':['lab.local/personal@'+os.environ['DIGEST']]}}))\n"); crictl.chmod(0o755)
            ctr=self.dir/"fake-ctr"
            ctr.write_text("#!/usr/bin/env python3\nimport json,os,sys,pathlib\na=sys.argv[1:]\nstate=pathlib.Path(__file__).with_name('ctr-state')\nif 'list' in a or 'ls' in a:\n print('REF TYPE DIGEST SIZE PLATFORMS LABELS')\n if state.exists(): print('lab.local/personal@'+os.environ['DIGEST'],'application/vnd.oci.image.manifest.v1+json',os.environ['DIGEST'],'1.0 KiB linux/amd64 -')\nelif 'import' in a:\n state.write_text(os.environ['DIGEST'])\nelif 'run' in a:\n print('R57_PROBE_JSON:'+json.dumps({'checks':{'shell':True,'python':True,'pip':True,'venv':True,'coder_tini':True,'gpu_driver':True,'torch':True,'cuda_compute':True},'jupyter':True}))\n")
            ctr.chmod(0o755)
            pcfg=self.dir/"probe.json"; pcfg.write_text(json.dumps({"w2_url":"http://127.0.0.1:%d"%srv.server_address[1],"w2_token_file":str(token),"ctr":str(ctr),"crictl":str(crictl),"workspace_uid":1234,"workspace_gid":1234,"node_name":"lab-t4-01"}))
            env=os.environ.copy(); env["LAB_R57_PROBE_CONFIG"]=str(pcfg); env["DIGEST"]=digest
            base=pathlib.Path(__file__).resolve().parent
            req={"job_id":"job-h","lease_id":job["lease_id"],"digest":digest,"pool":"cpu","nodes":job["nodes"],"image_ref":"lab.local/personal@"+digest,"artifact":str(artifact)}
            proc=subprocess.run([str(base/"r57-probe-helper")],input=json.dumps(req),text=True,capture_output=True,env=env)
            self.assertEqual(proc.returncode,0,proc.stderr+proc.stdout)
            out=json.loads(proc.stdout); self.assertTrue(out["ok"]); self.assertTrue(out["jupyter"])
            # bad approved digest is rejected before execution
            bad=dict(req); bad["digest"]="sha256:"+"0"*64
            job["digest"]=bad["digest"]; job["action"]="probe"
            proc=subprocess.run([str(base/"r57-probe-helper")],input=json.dumps(bad),text=True,capture_output=True,env=env)
            self.assertNotEqual(proc.returncode,0)
            # expired lease/job is refused
            job["digest"]=digest; job["expires_at"]=1
            proc=subprocess.run([str(base/"r57-probe-helper")],input=json.dumps(req),text=True,capture_output=True,env=env)
            self.assertNotEqual(proc.returncode,0)
            # The node helper verifies the same job, artifact digest and local node, then inspects CRI.
            job["digest"]=digest; job["action"]="prepare"; job["expires_at"]=9999999999
            ncfg=self.dir/"node.json"; ncfg.write_text(json.dumps({"w2_url":"http://127.0.0.1:%d"%srv.server_address[1],"w2_token_file":str(token),"ctr":str(ctr),"crictl":str(crictl),"node_name":"lab-t4-01","namespace":"lab-r57-probe"}))
            nenv=os.environ.copy(); nenv["LAB_R57_NODE_CONFIG"]=str(ncfg); nenv["DIGEST"]=digest
            nreq={"job_id":"job-h","lease_id":job["lease_id"],"digest":digest,"pool":"cpu","nodes":["lab-t4-01"],"node":"lab-t4-01","image_ref":"lab.local/personal@"+digest,"artifact":str(artifact)}
            nproc=subprocess.run([str(base/"r57-node-helper"),"--node","lab-t4-01"],input=json.dumps(nreq),text=True,capture_output=True,env=nenv)
            self.assertEqual(nproc.returncode,0,nproc.stderr+nproc.stdout)
            nout=json.loads(nproc.stdout); self.assertTrue(nout["ok"]); self.assertEqual(nout["nodes"],["lab-t4-01"])
        finally:
            srv.shutdown(); srv.server_close()


    def test_w3_loopback_artifact_stream(self):
        import http.server, socketserver, threading
        path, digest = archive(self.dir); data = path.read_bytes()
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                if not self.path.startswith("/v1/artifacts/job-w/content?digest=") or self.headers.get("Authorization") != "Bearer w3-token":
                    self.send_response(403); self.end_headers(); return
                self.send_response(200); self.send_header("Content-Type","application/octet-stream"); self.end_headers(); self.wfile.write(data)
        srv=socketserver.TCPServer(("127.0.0.1",0),H); th=threading.Thread(target=srv.serve_forever,daemon=True); th.start()
        try:
            token=self.dir/"w3token"; token.write_text("w3-token")
            artifact=executors.HttpArtifact("http://127.0.0.1:%d"%srv.server_address[1], token)
            downloaded=artifact.fetch("job-w",digest)
            self.assertEqual(pathlib.Path(downloaded).read_bytes(), data)
            info=oci.verify_archive(downloaded,digest); self.assertEqual(info["architecture"],"amd64")
            pathlib.Path(downloaded).unlink()
        finally:
            srv.shutdown(); srv.server_close()


    def test_layer_link_safety_positive_and_negative(self):
        valid = [("usr/lib/os-release", "file", b"id"), ("etc/os-release", "symlink", "../usr/lib/os-release"),
                 ("bin", "symlink", "usr/bin"), ("usr/bin/dash", "file", b"sh"), ("usr/bin/sh", "symlink", "dash"),
                 ("usr/bin/tool", "file", b"tool"), ("usr/bin/tool2", "hardlink", "usr/bin/tool"),
                 ("abs", "symlink", "/usr/bin/dash")]
        path, digest = archive(self.dir, entries=valid)
        self.assertEqual(oci.verify_archive(path, digest)["architecture"], "amd64")
        positive = [(".", "dir", b""), ("./bin/sh", "file", b"sh"), ("./usr", "dir", b""), ("./usr/bin/sh", "file", b"sh2")]
        root_path, root_digest = archive(self.dir, entries=positive)
        self.assertEqual(oci.verify_archive(root_path, root_digest)["architecture"], "amd64")
        for name, entries in [
            ("escape", [("etc/bad", "symlink", "../../outside")]),
            ("cycle", [("a", "symlink", "b"), ("b", "symlink", "a")]),
            ("hard-escape", [("usr/bin/tool", "file", b"x"), ("usr/bin/tool2", "hardlink", "../outside")]),
            ("special", [("dev/null", "device", b"")]),
            ("absolute-escape", [("x", "symlink", "/../../outside")]),
            ("root-file", [(".", "file", b"x")]),
            ("root-link", [(".", "symlink", "usr")]),
            ("duplicate-path", [("a", "file", b"x"), ("./a", "file", b"y")]),
            ("double-slash", [("a//b", "file", b"x")]),
        ]:
            bad, bad_digest = archive(self.dir, entries=entries)
            with self.assertRaises(oci.ImageError, msg=name): oci.verify_archive(bad, bad_digest)

if __name__ == "__main__": unittest.main()

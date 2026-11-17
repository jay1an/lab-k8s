#!/usr/bin/env python3
"""Exercise installed-layout and importer entry points without root/live writes.

The HTTP server is a loopback protocol fixture, not a real Coder acceptance.
Only synthetic credentials are used. It captures the actual publisher bodies.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[2]


def run(out):
    checks = []
    mode = os.environ.get("R13_PUBLISH_MODE", "free-gate")
    if mode not in ("acl", "free-gate"):
        raise ValueError("R13_PUBLISH_MODE must be acl or free-gate")
    def check(name, passed, **evidence):
        checks.append(dict(name=name, passed=bool(passed), **evidence))

    env = {k: v for k, v in os.environ.items()
           if k not in ("LAB_STORAGE_REPO", "PYTHONPATH")}
    with tempfile.TemporaryDirectory(prefix="entry-", dir=out) as tmp:
        tmp = Path(tmp)
        # Use the actual installer output, without writing /opt or host units.
        dest = tmp / "opt/lab-storage"
        helper = Path(os.environ.get("R13_QUOTA_HELPER", "/home/jay1an/coder/target-r10/build-20261116T155227Z/compiled-storage/quota-helper"))
        p = subprocess.run(["sh", str(ROOT / "deploy/storage/candidate/install.sh"),
                            "--source", str(ROOT), "--helper", str(helper), "--dest", str(dest),
                            "--ref", "qa", "--execute", "--no-units"],
                           env=env, text=True, capture_output=True)
        (out / "installed-layout.log").write_text(p.stdout + p.stderr)
        check("actual-installer-builds-private-layout", p.returncode == 0, exit=p.returncode)
        release = dest / "releases/current"
        p = subprocess.run([str(release / "lab-storagectl"), "--help"],
                           cwd="/tmp", env=env, text=True, capture_output=True)
        (out / "installed-help.log").write_text(p.stdout + p.stderr)
        check("installed-entrypoint-loads-without-checkout", p.returncode == 0,
              exit=p.returncode)
        units = ROOT / "deploy/storage/candidate"
        for unit in ("lab-storage-executor", "lab-storage-runner"):
            start = next(line.split("=", 1)[1].split()[0]
                         for line in (units / (unit + ".service")).read_text().splitlines()
                         if line.startswith("ExecStart="))
            check(unit + "-path-matches-installer", (tmp / start.lstrip("/")).is_file(),
                  exec_start=start)
        cfg_path = tmp / "executor.json"
        shutil.copyfile(ROOT / "deploy/storage/candidate/executor.json", cfg_path)
        cfg_path.chmod(0o600)
        code = ("import sys;sys.path.insert(0,sys.argv[1]);from lab_storage.config import load;"
                "c=load(sys.argv[2]);assert c['applyPublicClaims'] is False;"
                "assert c['runner']['endpoint']=='http://127.0.0.1:18100';print('config ok')")
        p = subprocess.run(["python3", "-c", code, str(release), str(cfg_path)], cwd="/tmp",
                           env={**env, "LAB_STORAGE_REPO": str(release)}, capture_output=True, text=True)
        (out / "installed-config.log").write_text(p.stdout + p.stderr)
        check("installed-package-loads-candidate-config", p.returncode == 0, exit=p.returncode)

        calls = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                self.handle_call()
            def do_POST(self):
                self.handle_call()
            def do_PATCH(self):
                self.handle_call()
            def handle_call(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                is_json = self.headers.get("Content-Type", "").startswith("application/json")
                body = json.loads(raw) if raw and is_json else None
                calls.append(dict(method=self.command, path=self.path, body=body))
                status = 200
                if self.path == "/api/v2/entitlements":
                    result = {"features": {"template_rbac": {"enabled": mode == "acl"}}}
                elif self.path == "/api/v2/files":
                    result = {"hash": "synthetic-file"}
                elif self.path.endswith("/templateversions"):
                    result = {"id": "synthetic-version", "job": {"id": "synthetic-job"}}
                elif "/provisionerjobs/" in self.path:
                    result = {"status": "succeeded"}
                elif self.path.endswith("/templates"):
                    result = {"id": "synthetic-template", "description": ""}
                elif self.path.endswith("/acl") and self.command == "PATCH":
                    if set(body or {}) != {"user_perms", "group_perms"}:
                        status, result = 400, {"message": "wrong ACL fields"}
                    else:
                        result = {"message": "ok"}
                elif self.path.endswith("/acl") and self.command == "GET":
                    result = {"users": [{"id": uid, "role": "use"} for uid in (
                        "22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333")], "group": []}
                elif self.command == "PATCH":
                    status = 500
                    result = {"detail": "execute transaction: update template metadata: unauthorized: rbac: forbidden"}
                else:
                    result = {"id": "synthetic-template", "description": ""}
                encoded = json.dumps(result).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        token = tmp / "synthetic-token"
        token.write_text("qa-synthetic-not-a-live-token")
        token.chmod(0o600)
        joint = tmp / "joint.json"
        joint.write_text(json.dumps({"personal_homes": {
            "22222222-2222-4222-8222-222222222222": {
                "namespace": "coder-u-22222222-2222-4222-8222-222222222222",
                "claim": "home-22222222222242228222222222222222", "uid": 10001,
                "tier": "basic", "gpu_standard": 0, "gpu_premium": 0,
                "scratch_class": "", "scratch_max_gib": 0}}, "coder_ca_config_map": "qa-public-ca"}))
        command = ["sh", str(ROOT / "deploy/coder-candidate/platform/cpu-pilot/template-import.sh"),
                   "--coder-url", f"http://127.0.0.1:{server.server_port}",
                   "--admin-token-file", str(token), "--member-token-file", str(token),
                   "--org", "11111111-1111-4111-8111-111111111111", "--template", "qa-cpu",
                   "--members", "22222222-2222-4222-8222-222222222222,33333333-3333-4333-8333-333333333333",
                   "--mode", mode,
                   "--joint-inputs", str(joint),
                   "--var-file", str(ROOT / "deploy/coder-pilot/workspace/profiles/cpu-small.tfvars"),
                   "--outdir", str(tmp / "publish"), "--apply"]
        try:
            p = subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True, timeout=30)
            (out / "importer.log").write_text(p.stdout + p.stderr)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
        (out / "publisher-requests.json").write_text(json.dumps(calls, indent=2))
        check("importer-completes-positive-protocol-path", p.returncode == 0, exit=p.returncode)
        version = next((c["body"] for c in calls
                        if c["method"] == "POST" and c["path"].endswith("/templateversions")), {})
        variables = {v["name"]: v["value"] for v in version.get("user_variable_values", [])}
        required = {"default_cpu": "2", "default_memory": "4", "gpu_model": "none",
                    "workspace_image": "lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab"}
        check("selected-profile-reaches-version-request", all(variables.get(k) == v for k, v in required.items()),
              actual_variable_names=sorted(variables))
        check("trusted-home-and-ca-reach-version-request", "22222222-2222-4222-8222-222222222222" in
              json.loads(variables.get("personal_homes", "{}")) and variables.get("coder_ca_config_map") == "qa-public-ca")
        template = next((c["body"] for c in calls
                         if c["method"] == "POST" and c["path"].endswith("/templates")), {})
        check("template-visibility-matches-explicit-mode", template.get("disable_everyone_group_access") is (mode == "acl"),
              create_body=template)
        acl_calls = [c for c in calls if c["path"].endswith("/acl")]
        valid_acl = (any(c["method"] == "PATCH" and set(c["body"] or {}) == {"user_perms", "group_perms"} for c in acl_calls)
                     and any(c["method"] == "GET" for c in acl_calls)) if mode == "acl" else not acl_calls
        check("ACL-behavior-matches-explicit-mode", valid_acl, mode=mode)

    result = {"live_writes": False, "root": False, "protocol_fixture_only": True,
              "passed": sum(c["passed"] for c in checks), "failed": sum(not c["passed"] for c in checks),
              "checks": checks}
    (out / "entry-results.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    return int(result["failed"] > 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out.mkdir(mode=0o700, parents=True, exist_ok=True)
    raise SystemExit(run(args.out.resolve()))

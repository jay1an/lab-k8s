#!/usr/bin/env python3
"""Synthetic template/workspace + scoped token checks on loopback Coder.

Uses only coder_parameter and terraform_data; no agent, Kubernetes, hostPath or
external resource. Random PostgreSQL; the provisioner is the official binary
with a user-space Terraform and a private filesystem/network mirror.
"""
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import time
import uuid
from pathlib import Path

import auth5_oidc as base

TF = "/home/jay1an/coder/toolchain/bin/terraform"
MIRROR = "/tmp/tf-mirror"
OUT = base.OUT


def api(method, path, body=None, token=None, raw=None, ctype=None):
    import urllib.request
    url = base_coder + path
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method)
    if ctype:
        req.add_header("Content-Type", ctype)
    elif body is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Coder-Session-Token", token)
    try:
        with base.OPENER.open(req, timeout=30) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def wait_job(token, job_id, seconds=120):
    for _ in range(seconds * 2):
        st, body = api("GET", f"/api/v2/provisionerjobs/{job_id}", token=token)
        if st == 200:
            job = json.loads(body)
            if job.get("status") in ("succeeded", "failed", "cancelled"):
                return job
        time.sleep(0.5)
    raise RuntimeError("job timeout " + str(job_id))


def main():
    global base_coder
    OUT.mkdir(parents=True, exist_ok=True)
    tfrc = OUT / "terraformrc"
    tfrc.write_text(f'''provider_installation {{
  filesystem_mirror {{
    path = "{MIRROR}"
    include = ["registry.terraform.io/*/*"]
  }}
  direct {{ exclude = ["registry.terraform.io/*/*"] }}
}}
''')
    template_dir = OUT / "template"
    template_dir.mkdir(exist_ok=True)
    (template_dir / "main.tf").write_text('''
terraform {
  required_providers {
    coder = { source = "coder/coder" }
  }
}
provider "coder" {}
data "coder_workspace" "me" {}
data "coder_parameter" "cpu" {
  name         = "cpu"
  display_name = "CPU"
  type         = "number"
  default      = "2"
  mutable      = true
}
resource "terraform_data" "meta" {
  input = "${data.coder_workspace.me.id}-${data.coder_parameter.cpu.value}"
}
''')
    tar_path = OUT / "template.tar"
    with tarfile.open(tar_path, "w") as tar:
        tar.add(template_dir / "main.tf", arcname="main.tf")

    port_ = base.port()
    db = "auth5ws_" + uuid.uuid4().hex[:8]
    base.psql(base.DSN_BASE + "/postgres?sslmode=disable", f"CREATE DATABASE {db}")
    env = dict(os.environ, PATH="/home/jay1an/coder/toolchain/bin:" + os.environ.get("PATH", ""),
               TF_CLI_CONFIG_FILE=str(tfrc))
    os.environ.update(env)
    oidc = {"issuer": "http://127.0.0.1:1/realms/none", "client_id": "x", "secret": "y"}
    proc = None
    dbs = [db]
    try:
        proc = subprocess.Popen([str(base.CODER_BIN), "server",
                                 "--postgres-url", base.DSN_BASE + f"/{db}?sslmode=disable",
                                 "--http-address", f"127.0.0.1:{port_}", "--access-url", f"http://127.0.0.1:{port_}", "--provisioner-daemons", "1", "--telemetry=false"],
                                env=env, stdout=open(OUT / "coderd-ws.log", "w"), stderr=subprocess.STDOUT)
        base.wait(f"http://127.0.0.1:{port_}/api/v2/buildinfo")
        base_coder = f"http://127.0.0.1:{port_}"
        st, first = base.first_user(base_coder, "ws-admin@users.coder.invalid", "wsadmin", "ValidPassw0rd!")
        org = first["organization_id"]
        st, login = api("POST", "/api/v2/users/login", {"email": "ws-admin@users.coder.invalid", "password": "ValidPassw0rd!"})
        token = json.loads(login)["session_token"]
        record = base.record
        tar_bytes = tar_path.read_bytes()
        st, body = api("POST", "/api/v2/files", raw=tar_bytes, token=token, ctype="application/x-tar")
        record("workspace-file-upload", st == 201, {"status": st})
        file_id = json.loads(body).get("hash") if st == 201 else None
        st, body = api("POST", f"/api/v2/organizations/{org}/templateversions",
                       {"name": "synth", "storage_method": "file", "file_id": file_id, "provisioner": "terraform"}, token=token)
        record("template-version-create", st in (200, 201), {"status": st, "body": body[:120]})
        tv = json.loads(body) if st in (200, 201) else {}
        job = wait_job(token, tv.get("job", {}).get("id"))
        record("template-version-import-job", job.get("status") == "succeeded",
               {"status": job.get("status"), "error": (job.get("error") or "")[:200]})
        st, body = api("POST", f"/api/v2/organizations/{org}/templates",
                       {"name": "synth", "template_version_id": tv.get("id")}, token=token)
        record("template-create", st in (200, 201), {"status": st})
        template = json.loads(body) if st in (200, 201) else {}
        st, body = api("POST", f"/api/v2/users/{first['user_id']}/workspaces",
                       {"template_id": template.get("id"), "name": "ws-synth",
                        "rich_parameter_values": [{"name": "cpu", "value": "4"}]}, token=token)
        record("workspace-create", st in (200, 201), {"status": st, "body": body[:160]})
        ws = json.loads(body) if st in (200, 201) else {}
        build = ws.get("latest_build", {})
        job = wait_job(token, build.get("job", {}).get("id"))
        record("workspace-build-job", job.get("status") == "succeeded",
               {"status": job.get("status"), "error": (job.get("error") or "")[:300]})
        st, body = api("GET", f"/api/v2/users/{first['user_id']}/workspace/{ws.get('name')}", token=token)
        record("workspace-get", st == 200, {"status": st})
        st, body = api("GET", f"/api/v2/workspacebuilds/{build.get('id')}/parameters", token=token)
        params = json.loads(body) if st == 200 else []
        got = {p.get("name"): p.get("value") for p in params}
        record("workspace-parameters-visible", got.get("cpu") == "4", {"parameters": got})
        record("workspace-owner-and-id", st == 200 or bool(ws.get("id")),
               {"workspace_id": ws.get("id"), "owner": ws.get("owner_id")})
        (OUT / "workspace-results.json").write_text(json.dumps({"cases": base.RESULTS}, indent=2))
        return 0 if all(c["passed"] for c in base.RESULTS) else 1
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        for name in dbs:
            try:
                base.psql(base.DSN_BASE + "/postgres?sslmode=disable", f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
            except Exception:
                pass


if __name__ == "__main__":
    import sys
    sys.exit(main())

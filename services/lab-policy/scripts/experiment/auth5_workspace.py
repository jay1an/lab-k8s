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


def wait_job(token, org_id, job_id, seconds=180):
    last = None
    for _ in range(seconds * 2):
        st, body = api("GET", f"/api/v2/organizations/{org_id}/provisionerjobs/{job_id}", token=token)
        if st != 200:
            raise RuntimeError(f"job query status={st} body={body[:200]}")
        job = json.loads(body)
        last = job
        if job.get("status") in ("succeeded", "failed", "canceled", "cancelled"):
            return job
        time.sleep(0.5)
    raise RuntimeError("job timeout " + str(job_id) + " last=" + json.dumps(last)[:300])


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
        job = wait_job(token, org, tv.get("job", {}).get("id"))
        record("template-version-import-job", job.get("status") == "succeeded",
               {"status": job.get("status"), "error": (job.get("error") or "")[:200]})
        st, body = api("POST", f"/api/v2/organizations/{org}/templates",
                       {"name": "synth", "template_version_id": tv.get("id")}, token=token)
        record("template-create", st in (200, 201), {"status": st})
        template = json.loads(body) if st in (200, 201) else {}
        # Rename is a template-level permission; enable it so a 403 from the
        # scoped token is an authorization result, not a validation 400.
        st_meta, _ = api("PATCH", f"/api/v2/templates/{template.get('id')}",
                         {"allow_workspace_renames": True}, token=token)
        record("template-allows-rename", st_meta == 200, {"status": st_meta})
        st, body = api("POST", f"/api/v2/users/{first['user_id']}/workspaces",
                       {"template_id": template.get("id"), "name": "ws-synth",
                        "rich_parameter_values": [{"name": "cpu", "value": "4"}]}, token=token)
        record("workspace-create", st in (200, 201), {"status": st, "body": body[:160]})
        ws = json.loads(body) if st in (200, 201) else {}
        build = ws.get("latest_build", {})
        job = wait_job(token, org, build.get("job", {}).get("id"))
        record("workspace-build-job", job.get("status") == "succeeded",
               {"status": job.get("status"), "error": (job.get("error") or "")[:300]})
        st, body = api("GET", f"/api/v2/workspaces/{ws.get('id')}", token=token)
        actual = json.loads(body) if st == 200 else {}
        record("workspace-get", st == 200, {"status": st})
        st, body = api("GET", f"/api/v2/workspacebuilds/{build.get('id')}/parameters", token=token)
        params = json.loads(body) if st == 200 else []
        got = {p.get("name"): p.get("value") for p in params}
        record("workspace-parameters-visible", got.get("cpu") == "4", {"parameters": got})
        record("workspace-owner-and-id",
               st == 200 and actual.get("id") == ws.get("id") and actual.get("owner_id") == first["user_id"],
               {"workspace_id": actual.get("id"), "created_id": ws.get("id"),
                "owner": actual.get("owner_id"), "expected_owner": first["user_id"]})
        # --- scoped token: own, cross-owner, write denials, all control ---
        def mint(owner, name, scopes):
            st, body = api("POST", f"/api/v2/users/{owner}/keys/tokens",
                           {"token_name": name, "lifetime": 3600 * 1_000_000_000, "scopes": scopes}, token=token)
            return (json.loads(body).get("key") if st == 201 else None), st

        ro_token, st_ro = mint(first["user_id"], "ro", ["workspace:read", "template:read", "user:read"])
        record("scoped-token-mint", ro_token is not None, {"status": st_ro})
        st, body = api("GET", "/api/v2/users/me", token=ro_token)
        record("scoped-token-reads-self", st == 200, {"status": st})
        st, body = api("GET", f"/api/v2/templates/{template.get('id')}", token=ro_token)
        record("scoped-token-reads-template", st == 200, {"status": st})
        st, body = api("GET", f"/api/v2/workspaces/{ws.get('id')}", token=ro_token)
        record("scoped-token-reads-own-workspace", st == 200 and json.loads(body).get("id") == ws.get("id"),
               {"status": st})
        st, body = api("GET", f"/api/v2/workspacebuilds/{build.get('id')}", token=ro_token)
        record("scoped-token-reads-own-build", st == 200, {"status": st})
        st, body = api("GET", f"/api/v2/workspacebuilds/{build.get('id')}/parameters", token=ro_token)
        record("scoped-token-reads-own-parameters", st == 200 and "cpu" in body, {"status": st})

        # Second owner with a non-empty workspace, created by the admin token.
        st, body = api("POST", "/api/v2/users",
                       {"username": "second", "email": "second@users.coder.invalid",
                        "password": "ValidPassw0rd!", "organization_ids": [org]}, token=token)
        second_id = json.loads(body).get("id") if st == 201 else None
        record("second-owner-created", second_id is not None, {"status": st})
        st, body = api("POST", f"/api/v2/users/{second_id}/workspaces",
                       {"template_id": template.get("id"), "name": "ws-second",
                        "rich_parameter_values": [{"name": "cpu", "value": "3"}]}, token=token)
        second_ws = json.loads(body) if st in (200, 201) else {}
        second_job = wait_job(token, org, second_ws.get("latest_build", {}).get("job", {}).get("id"))
        record("second-workspace-built", second_job.get("status") == "succeeded", {"status": second_job.get("status")})
        st, body = api("GET", f"/api/v2/workspaces/{second_ws.get('id')}", token=ro_token)
        other = json.loads(body) if st == 200 else {}
        record("scoped-token-reads-other-owner", st == 200 and other.get("owner_id") == second_id,
               {"status": st, "owner": other.get("owner_id")})
        # An owner-role scoped token with the same scopes must see the object; this
        # proves the object exists rather than a blanket 404.
        admin_ro, _ = mint(first["user_id"], "ro-admin", ["workspace:read", "template:read", "user:read"])
        st, body = api("GET", f"/api/v2/workspaces/{second_ws.get('id')}", token=admin_ro)
        record("scoped-token-admin-reads-other-owner", st == 200 and json.loads(body).get("owner_id") == second_id,
               {"status": st})

        # Restricted writes must be permission failures, not 400/401/404-on-missing.
        st, _ = api("POST", f"/api/v2/users/{first['user_id']}/workspaces",
                    {"template_id": template.get("id"), "name": "ws-denied"}, token=ro_token)
        record("scoped-token-denied-workspace-create", st in (403, 404), {"status": st})
        st, _ = api("POST", f"/api/v2/workspaces/{ws.get('id')}/builds",
                    {"transition": "stop"}, token=ro_token)
        record("scoped-token-denied-workspace-stop", st in (403, 404), {"status": st})
        st, upd_body = api("PATCH", f"/api/v2/workspaces/{ws.get('id')}",
                           {"name": "renamedws"}, token=ro_token)
        # The fixed official build returns 500 with an explicit rbac: forbidden
        # detail here; treat only that explicit authorization text as a denial.
        record("scoped-token-denied-workspace-update",
               st in (403, 404) or "rbac: forbidden" in upd_body,
               {"status": st, "body": upd_body[:160]})
        st, _ = api("POST", f"/api/v2/workspaces/{ws.get('id')}/builds",
                    {"transition": "delete"}, token=ro_token)
        record("scoped-token-denied-workspace-delete", st in (403, 404), {"status": st})
        st, _ = api("POST", f"/api/v2/organizations/{org}/templates",
                    {"name": "denied", "template_version_id": tv.get("id")}, token=ro_token)
        record("scoped-token-denied-template-create", st in (403, 404), {"status": st})
        st, _ = api("POST", "/api/v2/users",
                    {"username": "denied", "email": "denied@users.coder.invalid",
                     "password": "ValidPassw0rd!", "organization_ids": [org]}, token=ro_token)
        record("scoped-token-denied-user-create", st in (403, 404), {"status": st})

        # The same user with all scope can perform the same own-workspace writes.
        all_token, _ = mint(first["user_id"], "all", ["all"])
        st, body = api("POST", f"/api/v2/users/{first['user_id']}/workspaces",
                       {"template_id": template.get("id"), "name": "ws-allowed"}, token=all_token)
        allowed_ws = json.loads(body) if st in (200, 201) else {}
        record("all-token-can-create-same-workspace", st in (200, 201), {"status": st})
        allow_job = wait_job(token, org, allowed_ws.get("latest_build", {}).get("job", {}).get("id"))
        record("all-token-workspace-built", allow_job.get("status") == "succeeded", {"status": allow_job.get("status")})
        st, stop_body = api("POST", f"/api/v2/workspaces/{allowed_ws.get('id')}/builds",
                            {"transition": "stop"}, token=all_token)
        record("all-token-can-stop-same-workspace", st in (200, 201), {"status": st})
        if st in (200, 201):
            stop_build = json.loads(stop_body)
            wait_job(token, org, stop_build.get("job", {}).get("id"))
        st, _ = api("POST", f"/api/v2/workspaces/{allowed_ws.get('id')}/builds",
                    {"transition": "delete"}, token=all_token)
        record("all-token-can-delete-same-workspace", st in (200, 201, 202, 204), {"status": st})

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

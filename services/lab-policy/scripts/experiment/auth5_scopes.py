#!/usr/bin/env python3
"""C2: RO vs ALL scopes on identical valid requests from the same owner S."""
import json
import os
import subprocess
import sys
import tarfile
import time
import uuid
from pathlib import Path

import auth5_oidc as A
import auth5_migration as M

RESULTS = []
TF_MIRROR = "/tmp/tf-mirror"
DBS = []
TF_BIN = "/home/jay1an/coder/toolchain/bin/terraform"


def authz_500(status, body, kind):
    """Only the fixed v2.38.7 authorization detail strings count as a denial."""
    if status != 500:
        return False
    try:
        parsed = json.loads(body)
    except Exception:
        return False
    if not isinstance(parsed, dict):
        return False
    detail = parsed.get("detail")
    allowed = {
        "workspace": "unauthorized: rbac: forbidden",
        "user": "unauthorized: rbac: forbidden",
        "template": "execute transaction: update template metadata: unauthorized: rbac: forbidden",
    }
    return isinstance(detail, str) and detail == allowed.get(kind)


def record(name, ok, evidence):
    RESULTS.append({"case": name, "passed": bool(ok), "evidence": evidence})
    print(json.dumps(RESULTS[-1], ensure_ascii=False), flush=True)


def create_version(base, token, org, workdir, name):
    workdir.mkdir(parents=True, exist_ok=True)
    main = workdir / "main.tf"
    main.write_text('''
terraform {
  required_providers { coder = { source = "coder/coder" } }
}
provider "coder" {}
data "coder_workspace" "me" {}
data "coder_parameter" "cpu" {
  name = "cpu"
  display_name = "CPU"
  type = "number"
  default = "2"
  mutable = true
}
resource "terraform_data" "meta" { input = "${data.coder_workspace.me.id}-${data.coder_parameter.cpu.value}" }
''')
    fmt = subprocess.run([TF_BIN, "fmt", str(main)], capture_output=True, text=True)
    check = subprocess.run([TF_BIN, "fmt", "-check", str(main)], capture_output=True, text=True)
    record("C2-template-v2-terraform-fmt", fmt.returncode == 0 and check.returncode == 0,
           {"fmt": fmt.returncode, "check": check.returncode})
    tar = workdir / "v.tar"
    with tarfile.open(tar, "w") as handle:
        handle.add(main, arcname="main.tf")
    st, body = M.api(base, "POST", "/files", raw=tar.read_bytes(), token=token, ctype="application/x-tar")
    assert st in (200, 201), (st, body[:160])
    file_id = json.loads(body)["hash"]
    st, body = M.api(base, "POST", f"/organizations/{org}/templateversions",
                     {"name": name, "storage_method": "file", "file_id": file_id, "provisioner": "terraform"},
                     token=token)
    assert st in (200, 201), (st, body[:160])
    tv = json.loads(body)
    job = M.wait_job(base, token, org, tv["job"]["id"])
    assert job.get("status") == "succeeded", job.get("error")
    return tv["id"]


def mint(base, owner, session_opener, name, scopes):
    st, _, body, _ = A.http("POST", base + f"/api/v2/users/{owner}/keys/tokens",
                            json_body={"token_name": name, "lifetime": 3600 * 1_000_000_000, "scopes": scopes},
                            opener=session_opener,
                            headers={"X-CSRF-TOKEN": next((c.value for c in session_opener.__dict__.get("_jar", []) if False), "")})
    return (json.loads(body).get("key") if st == 201 else None), st, body


def denied(status):
    return status in (403, 404)


def run():
    A.OUT.mkdir(parents=True, exist_ok=True); os.chmod(A.OUT, 0o700)
    port_ = A.port(); base = f"http://127.0.0.1:{port_}"
    A.ORIGINS.register(base)
    db = "auth5sc_" + uuid.uuid4().hex[:6]
    coderd = None
    try:
        A.psql(A.DSN_BASE + "/postgres?sslmode=disable", f"CREATE DATABASE {db}")
        DBS.append(db)
        tfdir = A.OUT / "tf"
        tfdir.mkdir(exist_ok=True)
        tfrc = tfdir / "terraformrc"
        tfrc.write_text(f'''provider_installation {{
  filesystem_mirror {{
    path = "{TF_MIRROR}"
    include = ["registry.terraform.io/*/*"]
  }}
  direct {{
    exclude = ["registry.terraform.io/*/*"]
  }}
}}
''')
        coderd = A.start_coderd(port_, A.DSN_BASE + f"/{db}?sslmode=disable",
                                None,
                                {"PATH": "/home/jay1an/coder/toolchain/bin:" + os.environ.get("PATH", ""),
                                 "TF_CLI_CONFIG_FILE": str(tfrc)},
                                provisioner_daemons=1)
        st, _, first, _ = A.http("POST", base + "/api/v2/users/first",
                                 json_body={"email": "svc@users.coder.invalid", "username": "svc",
                                            "password": "ValidPassw0rd!", "name": "Service"})
        first = json.loads(first); org = first["organization_id"]; S = first["user_id"]
        st, _, login, _ = A.http("POST", base + "/api/v2/users/login",
                                 json_body={"email": "svc@users.coder.invalid", "password": "ValidPassw0rd!"})
        session = json.loads(login)["session_token"]
        s_jar = A.new_jar(); s_op = A.CLIENT.opener(s_jar)
        A.http("POST", base + "/api/v2/users/login", json_body={"email": "svc@users.coder.invalid", "password": "ValidPassw0rd!"}, opener=s_op)
        csrf = next((c.value for c in s_jar if c.name == "csrf_token"), "")

        def api(method, path, body=None, token=None, opener=None):
            st, text = M.api(base, method, path, body=body, token=token, opener=opener)
            return st, text, text, None

        template_id, version_id = M.make_template(base, session, org, tfdir)
        fmt = subprocess.run([TF_BIN, "fmt", "-check", str(tfdir / "template" / "main.tf")],
                             capture_output=True, text=True)
        record("C2-template-terraform-fmt", fmt.returncode == 0,
               {"exit": fmt.returncode, "stderr": fmt.stderr[:120]})
        A.http("PATCH", base + f"/api/v2/templates/{template_id}",
               json_body={"allow_workspace_renames": True}, token=session)
        A_member = M.create_user(base, session, org, "membera", "membera@users.coder.invalid")
        B_member = M.create_user(base, session, org, "memberb", "memberb@users.coder.invalid")
        aws, abuild = M.create_workspace(base, session, org, A_member, template_id, "membera-ws", 4)
        bws, bbuild = M.create_workspace(base, session, org, B_member, template_id, "memberb-ws", 3)
        main_ws, main_build = M.create_workspace(base, session, org, S, template_id, "svc-main", 2)

        def token_for(name, scopes):
            st, _, body, _ = A.http("POST", base + f"/api/v2/users/{S}/keys/tokens",
                                    json_body={"token_name": name, "lifetime": 3600 * 1_000_000_000, "scopes": scopes},
                                    opener=s_op, headers={"X-CSRF-TOKEN": csrf})
            return (json.loads(body).get("key") if st == 201 else None), st
        RO, ro_st = token_for("ro", ["workspace:read", "template:read", "user:read"])
        ALL, all_st = token_for("all", ["all"])
        record("C2-tokens-minted", RO is not None and ALL is not None, {"ro": ro_st, "all": all_st})
        for name, key in (("ro", RO), ("all", ALL)):
            st, _, body, _ = A.http("GET", base + "/api/v2/users/me", token=key)
            record("C2-token-" + name + "-is-same-owner", st == 200 and json.loads(body).get("id") == S, {"status": st})

        # Cross-owner read with S.RO.
        st, _, body, _ = A.http("GET", base + f"/api/v2/workspaces/{aws}", token=RO)
        ws_view = json.loads(body) if st == 200 else {}
        stb, _, bbody, _ = A.http("GET", base + f"/api/v2/workspacebuilds/{abuild}", token=RO)
        stp, _, pbody, _ = A.http("GET", base + f"/api/v2/workspacebuilds/{abuild}/parameters", token=RO)
        params = {p["name"]: p["value"] for p in json.loads(pbody)} if stp == 200 else {}
        record("C2-S-RO-reads-A-workspace-build-params",
               st == 200 and ws_view.get("owner_id") == A_member and ws_view.get("id") == aws and
               stb == 200 and json.loads(bbody).get("workspace_id") == aws and params.get("cpu") == "4",
               {"workspace": st, "build": stb, "params": params})
        st, _, tbody, _ = A.http("GET", base + f"/api/v2/templates/{template_id}", token=RO)
        record("C2-S-RO-reads-template", st == 200, {"status": st})

        # Member A with same scopes: own read allowed, B hidden.
        a_jar = A.new_jar(); a_op = A.CLIENT.opener(a_jar)
        A.http("POST", base + "/api/v2/users/login", json_body={"email": "membera@users.coder.invalid", "password": "ValidPassw0rd!"}, opener=a_op)
        a_csrf = next((c.value for c in a_jar if c.name == "csrf_token"), "")
        st, _, abody, _ = A.http("POST", base + f"/api/v2/users/{A_member}/keys/tokens",
                                 json_body={"token_name": "ro-a", "lifetime": 3600 * 1_000_000_000,
                                            "scopes": ["workspace:read", "template:read", "user:read"]},
                                 opener=a_op, headers={"X-CSRF-TOKEN": a_csrf})
        ARO = json.loads(abody).get("key") if st == 201 else None
        st_me, _, meb, _ = A.http("GET", base + "/api/v2/users/me", token=ARO)
        st_own, _, ownb, _ = A.http("GET", base + f"/api/v2/workspaces/{aws}", token=ARO)
        st_other, _, _, _ = A.http("GET", base + f"/api/v2/workspaces/{bws}", token=ARO)
        record("C2-member-RO-self-and-own", st_me == 200 and json.loads(meb).get("id") == A_member and st_own == 200,
               {"me": st_me, "own": st_own})
        record("C2-member-RO-cannot-read-B", st_other in (403, 404), {"status": st_other})

        # ---------- write matrix ----------
        def get_ws(wid, token=ALL):
            st, _, body, _ = A.http("GET", base + f"/api/v2/workspaces/{wid}", token=token)
            return st, json.loads(body) if st == 200 else {}

        # 1 create workspace
        RO_create = {"template_id": template_id, "name": "ro-created",
                     "rich_parameter_values": [{"name": "cpu", "value": "5"}]}
        st_ro, _, _, _ = api("POST", f"/users/{S}/workspaces", RO_create, token=RO)
        st_check, _, _, _ = api("GET", f"/users/{S}/workspace/ro-created", token=ALL)
        record("C2-create-workspace-RO-denied", denied(st_ro), {"status": st_ro})
        record("C2-create-workspace-RO-not-created", st_check == 404, {"status": st_check})
        st_all, body, _, _ = api("POST", f"/users/{S}/workspaces", RO_create, token=ALL)
        created = json.loads(body) if st_all in (200, 201) else {}
        st_check2, _, _, _ = api("GET", f"/users/{S}/workspace/ro-created", token=ALL)
        record("C2-create-workspace-ALL-same-body", st_all == 201 and st_check2 == 200, {"status": st_all})
        created_build = created.get("latest_build", {}).get("id")
        job = M.wait_job(base, ALL, org, created.get("latest_build", {}).get("job", {}).get("id"))
        record("C2-create-workspace-ALL-build", job.get("status") == "succeeded", {"status": job.get("status")})

        # 2 stop running workspace
        pre = get_ws(main_ws)[1]
        stop_ro_st, stop_ro_body, _, _ = api("POST", f"/workspaces/{main_ws}/builds", {"transition": "stop"}, token=RO)
        post_ro = get_ws(main_ws)[1]
        record("C2-stop-RO-denied", denied(stop_ro_st) and
               post_ro.get("latest_build", {}).get("id") == pre.get("latest_build", {}).get("id") and
               post_ro.get("latest_build", {}).get("status") == pre.get("latest_build", {}).get("status"),
               {"status": stop_ro_st, "build_before": pre.get("latest_build", {}).get("id"),
                "build_after": post_ro.get("latest_build", {}).get("id"),
                "state_after": post_ro.get("latest_build", {}).get("status")})
        st_all, sbody, _, _ = api("POST", f"/workspaces/{main_ws}/builds", {"transition": "stop"}, token=ALL)
        stop_build = json.loads(sbody) if st_all in (200, 201) else {}
        job = M.wait_job(base, ALL, org, stop_build.get("job", {}).get("id"))
        post = get_ws(main_ws)[1]
        record("C2-stop-ALL-succeeds", job.get("status") == "succeeded" and
               post.get("latest_build", {}).get("status") == "stopped",
               {"status": st_all, "job": job.get("status"), "build": post.get("latest_build", {}).get("id"),
                "before": pre.get("latest_build", {}).get("id")})

        # 3 start stopped workspace
        stopped = get_ws(main_ws)[1]
        st_ro, _, _, _ = api("POST", f"/workspaces/{main_ws}/builds", {"transition": "start"}, token=RO)
        after_start_ro = get_ws(main_ws)[1]
        record("C2-start-RO-denied", denied(st_ro) and
               after_start_ro.get("latest_build", {}).get("id") == stopped.get("latest_build", {}).get("id") and
               after_start_ro.get("latest_build", {}).get("status") == "stopped",
               {"status": st_ro, "build_before": stopped.get("latest_build", {}).get("id"),
                "build_after": after_start_ro.get("latest_build", {}).get("id"),
                "state_after": after_start_ro.get("latest_build", {}).get("status")})
        st_all, sbody, _, _ = api("POST", f"/workspaces/{main_ws}/builds", {"transition": "start"}, token=ALL)
        start_build = json.loads(sbody) if st_all in (200, 201) else {}
        job = M.wait_job(base, ALL, org, start_build.get("job", {}).get("id"))
        record("C2-start-ALL-succeeds", job.get("status") == "succeeded", {"job": job.get("status")})

        # 4 change spec/params: stop first, then start with rich_parameter_values
        st_all, sbody, _, _ = api("POST", f"/workspaces/{main_ws}/builds", {"transition": "stop"}, token=ALL)
        stop_job = M.wait_job(base, ALL, org, json.loads(sbody)["job"]["id"])
        pre_change = get_ws(main_ws)[1]
        pre_params = {p["name"]: p["value"] for p in
                      json.loads(api("GET", f"/workspacebuilds/{pre_change['latest_build']['id']}/parameters", token=ALL)[1])}
        record("C2-change-params-precondition-stopped",
               stop_job.get("status") == "succeeded" and pre_change["latest_build"]["status"] == "stopped",
               {"job": stop_job.get("status"), "status": pre_change["latest_build"]["status"]})
        change = {"transition": "start", "rich_parameter_values": [{"name": "cpu", "value": "6"}]}
        st_ro, _, _, _ = api("POST", f"/workspaces/{main_ws}/builds", change, token=RO)
        after_change_ro = get_ws(main_ws)[1]
        record("C2-change-params-RO-denied", denied(st_ro) and
               after_change_ro.get("latest_build", {}).get("id") == pre_change["latest_build"]["id"] and
               pre_params.get("cpu") == "2",
               {"status": st_ro, "build_before": pre_change["latest_build"]["id"],
                "build_after": after_change_ro.get("latest_build", {}).get("id"), "pre_params": pre_params})
        st_all, cbody, _, _ = api("POST", f"/workspaces/{main_ws}/builds", change, token=ALL)
        cb = json.loads(cbody) if st_all in (200, 201) else {}
        job = M.wait_job(base, ALL, org, cb.get("job", {}).get("id"))
        st_p, _, _ = 0, None, None
        stp, _, pbody, _ = api("GET", f"/workspacebuilds/{cb.get('id')}/parameters", token=ALL)
        got = {p["name"]: p["value"] for p in json.loads(pbody)} if stp == 200 else {}
        record("C2-change-params-ALL-same-body", st_all == 201 and job.get("status") == "succeeded" and got.get("cpu") == "6",
               {"status": st_all, "params": got})

        # 5 delete created workspace
        st_ro, _, _, _ = api("POST", f"/workspaces/{created.get('id')}/builds", {"transition": "delete"}, token=RO)
        still_st, still_ws = get_ws(created.get("id"))
        record("C2-delete-RO-denied", denied(st_ro) and still_st == 200 and
               (still_ws.get("latest_build") or {}).get("status") != "deleted",
               {"status": st_ro, "get": still_st})
        st_all, dbody, _, _ = api("POST", f"/workspaces/{created.get('id')}/builds", {"transition": "delete"}, token=ALL)
        db_ = json.loads(dbody) if st_all in (200, 201) else {}
        job = M.wait_job(base, ALL, org, db_.get("job", {}).get("id"))
        st_del, del_ws = get_ws(created.get("id"))
        record("C2-delete-ALL-succeeds", st_all == 201 and job.get("status") == "succeeded" and
               (st_del in (404, 410) or del_ws.get("latest_build", {}).get("status") == "deleted"),
               {"status": st_all, "get": st_del,
                "build_status": (del_ws.get("latest_build") or {}).get("status")})

        # 6 rename (official 500 + rbac detail is a documented HTTP defect)
        st_ro, _, rbody, _ = api("PATCH", f"/workspaces/{main_ws}", {"name": "svc-renamed"}, token=RO)
        name_after_ro = get_ws(main_ws)[1].get("name")
        record("C2-rename-RO-denied-500-rbac", authz_500(st_ro, rbody, "workspace") and
               name_after_ro == "svc-main",
               {"status": st_ro, "detail": rbody[:120], "name": name_after_ro})
        st_all, _, _, _ = api("PATCH", f"/workspaces/{main_ws}", {"name": "svc-renamed"}, token=ALL)
        name_after_all = get_ws(main_ws)[1].get("name")
        record("C2-rename-ALL-same-body", st_all == 204 and name_after_all == "svc-renamed",
               {"status": st_all, "name": name_after_all})

        # 7 user profile
        prof = {"username": "svc", "name": "Service Renamed"}
        st_ro, pbody_ro, _, _ = api("PUT", f"/users/{S}/profile", prof, token=RO)
        me_now = api("GET", "/users/me", token=ALL)[1]
        profile_denied = denied(st_ro) or authz_500(st_ro, pbody_ro, "user")
        record("C2-profile-RO-denied", profile_denied and json.loads(me_now).get("name") == "Service",
               {"status": st_ro, "detail": pbody_ro[:120], "name": json.loads(me_now).get("name")})
        st_all, _, _, _ = api("PUT", f"/users/{S}/profile", prof, token=ALL)
        me_after = json.loads(api("GET", "/users/me", token=ALL)[1])
        record("C2-profile-ALL-same-body", st_all == 200 and me_after.get("name") == "Service Renamed",
               {"status": st_all, "name": me_after.get("name")})

        # 8 template metadata
        meta = {"description": "scoped-matrix"}
        st_ro, tbody_ro, _, _ = api("PATCH", f"/templates/{template_id}", meta, token=RO)
        before_desc = json.loads(api("GET", f"/templates/{template_id}", token=ALL)[1]).get("description", "")
        meta_denied = denied(st_ro) or authz_500(st_ro, tbody_ro, "template")
        record("C2-template-meta-RO-denied", meta_denied and before_desc != "scoped-matrix",
               {"status": st_ro, "detail": tbody_ro[:120], "description": before_desc})
        st_all, _, _, _ = api("PATCH", f"/templates/{template_id}", meta, token=ALL)
        after_desc = json.loads(api("GET", f"/templates/{template_id}", token=ALL)[1]).get("description", "")
        record("C2-template-meta-ALL-same-body", st_all == 200 and after_desc == "scoped-matrix",
               {"status": st_all, "description": after_desc})

        # 9 create template from an unbound version
        v2 = create_version(base, ALL, org, tfdir / "v2", "sc-new")
        payload = {"name": "sc-new", "template_version_id": v2}
        st_ro, _, _, _ = api("POST", f"/organizations/{org}/templates", payload, token=RO)
        names_before = [t["name"] for t in json.loads(api("GET", "/templates", token=ALL)[1])]
        record("C2-create-template-RO-denied", denied(st_ro) and "sc-new" not in names_before,
               {"status": st_ro, "exists": "sc-new" in names_before})
        st_all, _, _, _ = api("POST", f"/organizations/{org}/templates", payload, token=ALL)
        names_after = [t["name"] for t in json.loads(api("GET", "/templates", token=ALL)[1])]
        record("C2-create-template-ALL-same-body", st_all == 201 and "sc-new" in names_after,
               {"status": st_all})

        # 10 create user
        u = {"username": "scuser", "email": "scuser@users.coder.invalid",
             "password": "ValidPassw0rd!", "organization_ids": [org]}
        st_ro, ub_ro, _, _ = api("POST", "/users", u, token=RO)
        users_before = json.loads(api("GET", "/users", token=ALL)[1]).get("users", [])
        user_denied = denied(st_ro) or authz_500(st_ro, ub_ro, "user")
        record("C2-create-user-RO-denied", user_denied and not any(x["username"] == "scuser" for x in users_before),
               {"status": st_ro, "detail": ub_ro[:120]})
        st_all, _, _, _ = api("POST", "/users", u, token=ALL)
        users_after = json.loads(api("GET", "/users", token=ALL)[1]).get("users", [])
        record("C2-create-user-ALL-same-body", st_all == 201 and any(x["username"] == "scuser" for x in users_after),
               {"status": st_all})

        (A.OUT / "results.json").write_text(json.dumps({"cases": RESULTS}, indent=2))
        os.chmod(A.OUT / "results.json", 0o600)
        return 0 if all(c["passed"] for c in RESULTS) else 1
    finally:
        for proc in list(A.PROCESSES):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill(); proc.wait()

def main():
    rc = 0
    error = None
    try:
        rc = run()
    except BaseException as exc:
        error = exc
    failures = A.cleanup_databases(DBS)
    if error is not None:
        raise error
    return 1 if failures else rc


if __name__ == "__main__":
    sys.exit(main())

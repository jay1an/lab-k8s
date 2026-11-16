#!/usr/bin/env python3
"""C1: migrate a legacy empty-email account that owns a real workspace.

Keycloak + official Coder + synthetic Terraform template on loopback; random
PostgreSQL for Coder and Policy. No Kubernetes/NFS/real account.
"""
import json
import os
import subprocess
import shutil
import sys
import tarfile
import time
import uuid
from pathlib import Path

import auth5_oidc as A

TF = "/home/jay1an/coder/toolchain/bin/terraform"
MIRROR = "/tmp/tf-mirror"
RESULTS = []


def record(name, ok, evidence):
    RESULTS.append({"case": name, "passed": bool(ok), "evidence": evidence})
    print(json.dumps(RESULTS[-1], ensure_ascii=False), flush=True)


def api(base, method, path, body=None, token=None, raw=None, ctype=None, opener=None):
    headers = {}
    if token:
        headers["Coder-Session-Token"] = token
    if ctype:
        headers["Content-Type"] = ctype
    st, _, text, _ = A.http(method, base + "/api/v2" + path,
                            json_body=body if raw is None else None,
                            raw=raw, opener=opener, headers=headers)
    return st, text


def wait_job(base, token, org, job_id, seconds=120):
    for _ in range(seconds * 2):
        st, body = api(base, "GET", f"/organizations/{org}/provisionerjobs/{job_id}", token=token)
        if st != 200:
            raise RuntimeError(f"job query {st} {body[:160]}")
        job = json.loads(body)
        if job.get("status") in ("succeeded", "failed", "canceled"):
            return job
        time.sleep(0.5)
    raise RuntimeError("job timeout " + str(job_id))


def make_template(base, token, org, workdir):
    workdir.mkdir(parents=True, exist_ok=True)
    tfrc = workdir / "terraformrc"
    tfrc.write_text(f'''provider_installation {{
  filesystem_mirror {{
    path = "{MIRROR}"
    include = ["registry.terraform.io/*/*"]
  }}
  direct {{ exclude = ["registry.terraform.io/*/*"] }}
}}
''')
    tdir = workdir / "template"
    tdir.mkdir(exist_ok=True)
    (tdir / "main.tf").write_text('''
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
    tar = workdir / "template.tar"
    with tarfile.open(tar, "w") as handle:
        handle.add(tdir / "main.tf", arcname="main.tf")
    st, body = api(base, "POST", "/files", raw=tar.read_bytes(), token=token, ctype="application/x-tar")
    if st not in (200, 201):
        raise RuntimeError("file upload " + str(st))
    if st not in (200, 201):
        raise RuntimeError("file upload " + str(st) + " body=" + body[:200])
    file_id = json.loads(body)["hash"]
    st, body = api(base, "POST", f"/organizations/{org}/templateversions",
                   {"name": "mig", "storage_method": "file", "file_id": file_id, "provisioner": "terraform"},
                   token=token)
    if st not in (200, 201):
        raise RuntimeError("template version " + str(st) + body[:160])
    tv = json.loads(body)
    job = wait_job(base, token, org, tv["job"]["id"])
    if job.get("status") != "succeeded":
        raise RuntimeError("import job " + str(job.get("status")) + " " + str(job.get("error"))[:200])
    st, body = api(base, "POST", f"/organizations/{org}/templates",
                   {"name": "mig", "template_version_id": tv["id"]}, token=token)
    if st not in (200, 201):
        raise RuntimeError("template create " + str(st))
    return json.loads(body)["id"], tv["id"]


def create_user(base, token, org, username, email):
    st, body = api(base, "POST", "/users",
                   {"username": username, "email": email, "password": "ValidPassw0rd!",
                    "organization_ids": [org]}, token=token)
    if st != 201:
        raise RuntimeError("user create " + str(st) + body[:160])
    return json.loads(body)["id"]


def create_workspace(base, token, org, owner, template, name, cpu):
    st, body = api(base, "POST", f"/users/{owner}/workspaces",
                   {"template_id": template, "name": name,
                    "rich_parameter_values": [{"name": "cpu", "value": str(cpu)}]}, token=token)
    if st not in (200, 201):
        raise RuntimeError("workspace create " + str(st) + body[:160])
    ws = json.loads(body)
    job = wait_job(base, token, org, ws["latest_build"]["job"]["id"])
    if job.get("status") != "succeeded":
        raise RuntimeError("build " + str(job.get("status")) + " " + str(job.get("error"))[:200])
    return ws["id"], ws["latest_build"]["id"]


def get_workspace(base, workspace_id, token=None, opener=None):
    if opener is not None:
        st, _, body, _ = A.http("GET", base + f"/api/v2/workspaces/{workspace_id}", opener=opener)
    else:
        st, body = api(base, "GET", f"/workspaces/{workspace_id}", token=token)
    return st, json.loads(body) if st == 200 else {}


def get_params(base, build_id, token=None, opener=None):
    if opener is not None:
        st, _, body, _ = A.http("GET", base + f"/api/v2/workspacebuilds/{build_id}/parameters", opener=opener)
    else:
        st, body = api(base, "GET", f"/workspacebuilds/{build_id}/parameters", token=token)
    return st, json.loads(body) if st == 200 else []


def run():
    A.OUT.mkdir(parents=True, exist_ok=True)
    os.chmod(A.OUT, 0o700)
    if not (A.OUT / "kc").exists():
        shutil.copytree(A.KC_SRC, A.OUT / "kc", symlinks=True)
    kc_port, coder_port = A.port(), A.port()
    kc_url = f"http://127.0.0.1:{kc_port}"
    base = f"http://127.0.0.1:{coder_port}"
    A.ORIGINS.register(kc_url)
    A.ORIGINS.register(base)
    realm, client_id, secret = "lab5", "coder", "migration-secret"
    env = dict(os.environ, JAVA_HOME=str(A.JAVA_HOME),
               PATH=f"{A.JAVA_HOME}/bin:" + os.environ.get("PATH", ""),
               KC_BOOTSTRAP_ADMIN_USERNAME="admin", KC_BOOTSTRAP_ADMIN_PASSWORD="admin-password")
    kc_log = open(A.OUT / "keycloak.log", "w")
    os.chmod(kc_log.name, 0o600)
    kc = subprocess.Popen([str(A.OUT / "kc" / "bin" / "kc.sh"), "start-dev", "--http-host", "127.0.0.1",
                           "--http-port", str(kc_port), "--hostname-strict", "false"],
                          env=env, stdout=kc_log, stderr=subprocess.STDOUT)
    coderd = None
    coder_db = "auth5mig_c_" + uuid.uuid4().hex[:6]
    policy_db = "auth5mig_p_" + uuid.uuid4().hex[:6]
    try:
        if kc.poll() is None:
            A.wait(kc_url + "/realms/master")
        admin = A.KC(kc_url, "admin", "admin-password")
        admin.login()
        admin.realm(realm)
        admin.client(realm, client_id, secret, base + "/api/v2/users/oidc/callback")

        tfdir = A.OUT / "tf"
        tfrc = tfdir / "terraformrc"
        A.psql(A.DSN_BASE + "/postgres?sslmode=disable", f"CREATE DATABASE {coder_db}")
        DBS.append(coder_db)
        coderd = A.start_coderd(coder_port, A.DSN_BASE + f"/{coder_db}?sslmode=disable",
                                {"issuer": kc_url + f"/realms/{realm}", "client_id": client_id, "secret": secret},
                                {"PATH": f"/home/jay1an/coder/toolchain/bin:" + os.environ.get("PATH", ""),
                                 "TF_CLI_CONFIG_FILE": str(tfrc),
                                 "CODER_OIDC_ALLOW_SIGNUPS": "false"},
                                provisioner_daemons=1)
        st, _, first, _ = A.http("POST", base + "/api/v2/users/first",
                                 json_body={"email": "admin@users.coder.invalid", "username": "admin",
                                            "password": "ValidPassw0rd!", "name": "Admin"})
        first = json.loads(first); org = first["organization_id"]
        st, _, login, _ = A.http("POST", base + "/api/v2/users/login",
                                 json_body={"email": "admin@users.coder.invalid", "password": "ValidPassw0rd!"})
        token = json.loads(login)["session_token"]

        # private terraform config before template creation
        tfdir.mkdir(parents=True, exist_ok=True)
        tfrc.write_text(f'''provider_installation {{
  filesystem_mirror {{ path = "{MIRROR}" include = ["registry.terraform.io/*/*"] }}
  direct {{ exclude = ["registry.terraform.io/*/*"] }}
}}
''')
        template_id, version_id = make_template(base, token, org, tfdir)

        amy_email = "amy@users.coder.invalid"
        ben_email = "ben@users.coder.invalid"
        amy = create_user(base, token, org, "amy", amy_email)
        ben = create_user(base, token, org, "ben", ben_email)
        aws, abuild = create_workspace(base, token, org, amy, template_id, "amy-ws", 4)
        bws, bbuild = create_workspace(base, token, org, ben, template_id, "ben-ws", 3)
        record("C1-real-workspaces-built", True,
               {"amy_ws": aws, "amy_build": abuild, "ben_ws": bws, "ben_build": bbuild})

        # Policy fixture created BEFORE migration and tied to the real build IDs.
        A.psql(A.DSN_BASE + "/postgres?sslmode=disable", f"CREATE DATABASE {policy_db}")
        DBS.append(policy_db)
        for migration in sorted((A.ROOT / "services/lab-policy/migrations").glob("*.sql")):
            A.psql(A.DSN_BASE + f"/{policy_db}?sslmode=disable", migration.read_text())
        for uid, name, home_uid, proj in ((amy, "amy", 21001, 71), (ben, "ben", 21002, 72)):
            A.psql(A.DSN_BASE + f"/{policy_db}?sslmode=disable",
                   f"INSERT INTO subjects (coder_user_id, username, tier, is_admin, status) "
                   f"VALUES ('{uid}','{name}','basic',false,'active');")
            A.psql(A.DSN_BASE + f"/{policy_db}?sslmode=disable",
                   f"INSERT INTO homes (coder_user_id, status, hard_limit_bytes, uid, gid, project_id, volume_name) "
                   f"VALUES ('{uid}','READY',10737418240,{home_uid},{home_uid},{proj},'home-{name}');")
        for uid, ws, build, pool, cpu, mem in ((amy, aws, abuild, "cpu", 4000, 8000000000),
                                               (ben, bws, bbuild, "gpu-standard", 3000, 6000000000)):
            res = str(uuid.uuid4())
            A.psql(A.DSN_BASE + f"/{policy_db}?sslmode=disable",
                   f"INSERT INTO reservations (id, subject_id, workspace_id, pool_id, cpu_millicores, memory_bytes, "
                   f"gpu_standard, gpu_premium, scratch_bytes, state, build_intent_id, created_at, expires_at, build_id, spec_revision) "
                   f"VALUES ('{res}','{uid}','{ws}','{pool}',{cpu},{mem},1,0,0,'COMMITTED','{uuid.uuid4()}',"
                   f"'2026-11-15T00:00:00Z','2026-11-16T00:00:00Z','{build}',1);")
            A.psql(A.DSN_BASE + f"/{policy_db}?sslmode=disable",
                   f"INSERT INTO workspace_bindings (workspace_id, coder_user_id, template_id, template_version_id, "
                   f"namespace, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, scratch_bytes, "
                   f"reservation_id, build_id, spec_revision, home_claim, owner_label) VALUES "
                   f"('{ws}','{uid}','{template_id}','{version_id}','coder-u-{uid}','{pool}',{cpu},{mem},1,0,0,"
                   f"'{res}','{build}',1,'home-{uid.replace(chr(45), '')}','{uid}');")

        def policy_snapshot():
            out = {}
            for table in ("subjects", "homes", "workspace_bindings", "reservations"):
                sql = f"SELECT row_to_json(t)::text FROM {table} t"
                out[table] = sorted(A.psql(A.DSN_BASE + f"/{policy_db}?sslmode=disable", sql).splitlines())
            return out

        st_aw, before_aws = get_workspace(base, aws, token=token)
        st_ap, before_aparams = get_params(base, abuild, token=token)
        st_bw, before_bws = get_workspace(base, bws, token=token)
        st_bp, before_bparams = get_params(base, bbuild, token=token)
        def ws_view(ws, params):
            return {"id": ws.get("id"), "owner_id": ws.get("owner_id"),
                    "template_id": ws.get("template_id"),
                    "template_version_id": ws.get("latest_build", {}).get("template_version_id"),
                    "build_id": ws.get("latest_build", {}).get("id"),
                    "params": {p["name"]: p["value"] for p in params}}
        baseline = {"amy": amy, "ben": ben, "template": template_id, "version": version_id,
                    "workspace_a": ws_view(before_aws, before_aparams),
                    "workspace_b": ws_view(before_bws, before_bparams),
                    "policy": policy_snapshot()}
        (A.OUT / "baseline.json").write_text(json.dumps(baseline, indent=2))
        os.chmod(A.OUT / "baseline.json", 0o600)
        record("C1-baseline-has-real-data", st_aw == 200 and before_aws.get("owner_id") == amy and
               baseline["workspace_a"]["params"].get("cpu") == "4" and
               baseline["workspace_b"]["params"].get("cpu") == "3",
               {"owner": before_aws.get("owner_id"), "params_a": baseline["workspace_a"]["params"],
                "bindings_nonempty_home_claim": all(
                    json.loads(row).get("home_claim") for row in baseline["policy"]["workspace_bindings"])})

        # ---- offline migration window: no Coder process may run here ----
        coderd.terminate(); coderd.wait(timeout=15)
        alive = sum(1 for p in A.PROCESSES if p.poll() is None)
        A.psql(A.DSN_BASE + f"/{coder_db}?sslmode=disable", "ALTER TABLE users DROP CONSTRAINT users_email_not_empty")
        salt = os.urandom(16); digest = __import__("hashlib").pbkdf2_hmac("sha256", b"12345", salt, 65535, 64)
        import base64 as b64
        legacy_hash = ("$pbkdf2-sha256$65535$" + b64.b64encode(salt).decode().rstrip("=") +
                       "$" + b64.b64encode(digest).decode().rstrip("="))
        A.psql(A.DSN_BASE + f"/{coder_db}?sslmode=disable",
               f"UPDATE users SET email='', hashed_password=decode('{legacy_hash.encode().hex()}','hex') WHERE id='{amy}'")
        empty_email = A.psql(A.DSN_BASE + f"/{coder_db}?sslmode=disable", f"SELECT email FROM users WHERE id='{amy}'")
        reserved = f"legacy-{amy}@users.coder.invalid"
        hash_before = A.psql(A.DSN_BASE + f"/{coder_db}?sslmode=disable",
                             f"SELECT encode(hashed_password,'hex') FROM users WHERE id='{amy}'")
        A.psql(A.DSN_BASE + f"/{coder_db}?sslmode=disable",
               f"UPDATE users SET email='{reserved}' WHERE id='{amy}'")
        def user_state(uid):
            return A.psql(A.DSN_BASE + f"/{coder_db}?sslmode=disable",
                          f"SELECT email||'|'||encode(hashed_password,'hex') FROM users WHERE id='{uid}'")
        a_state, b_state = user_state(amy), user_state(ben)
        conflict_rejected = []
        for candidate in (reserved, reserved.upper()):
            try:
                A.psql(A.DSN_BASE + f"/{coder_db}?sslmode=disable",
                       f"BEGIN; UPDATE users SET email='{candidate}' WHERE id='{ben}'; COMMIT;")
                conflict_rejected.append(False)
            except Exception as exc:
                detail = str(exc)
                conflict_rejected.append("23505" in detail or "duplicate key" in detail)
            assert user_state(ben) == b_state, "B changed during conflict test"
            assert user_state(amy) == a_state, "A changed during conflict test"
        A.psql(A.DSN_BASE + f"/{coder_db}?sslmode=disable",
               "ALTER TABLE users ADD CONSTRAINT users_email_not_empty CHECK (email <> '')")
        constraint = A.psql(A.DSN_BASE + f"/{coder_db}?sslmode=disable",
                            "SELECT convalidated FROM pg_constraint WHERE conname='users_email_not_empty' AND conrelid='users'::regclass")
        record("C1-offline-window-stayed-offline", alive == 0 and empty_email == "",
               {"alive_coders": alive, "empty_email": empty_email == ""})
        record("C1-conflicts-are-unique-violations", all(conflict_rejected),
               {"same_email": conflict_rejected[0], "uppercase": conflict_rejected[1],
                "a_state_unchanged": user_state(amy) == a_state, "b_state_unchanged": user_state(ben) == b_state})
        record("C1-constraint-restored-validated", constraint.strip() == "t",
               {"convalidated": constraint})
        record("C1-legacy-hash-unchanged", hash_before == user_state(amy).split("|", 1)[1],
               {"unchanged": True})

        coderd = A.start_coderd(coder_port, A.DSN_BASE + f"/{coder_db}?sslmode=disable",
                                {"issuer": kc_url + f"/realms/{realm}", "client_id": client_id, "secret": secret},
                                {"CODER_OIDC_ALLOW_SIGNUPS": "false"})
        amy_jar = A.new_jar()
        amy_op = A.CLIENT.opener(amy_jar)
        st, _, _, _ = A.http("POST", base + "/api/v2/users/login",
                             json_body={"email": reserved, "password": "12345"}, opener=amy_op)
        st_me, amy_me = A.me(amy_op, base)
        record("C1-old-password-after-email-mapping", st_me == 200 and amy_me.get("id") == amy,
               {"status": st_me, "same_uuid": amy_me.get("id") == amy})

        # Keycloak identity uses the same administrator-controlled email.
        admin.user(realm, "amy", reserved, "12345")
        st_c, _, conv_body, _ = A.http("POST", base + f"/api/v2/users/{amy}/convert-login",
                                       json_body={"to_type": "oidc", "password": "12345"}, opener=amy_op,
                                       headers={"X-CSRF-TOKEN": next((c.value for c in amy_jar if c.name == "csrf_token"), "")})
        state = json.loads(conv_body).get("state_string") if st_c in (200, 201) else None
        record("C1-convert-returns-state", bool(state), {"status": st_c})
        if state:
            A.browser_login(base + "/api/v2/users/oidc/callback?oidc_merge_state=" +
                            A.urllib.parse.quote(state) + "&redirect=%2Flogin", amy_jar, None, "amy", "12345")
        fresh_jar = A.new_jar()
        _, _, _, fresh = A.browser_login(base + "/api/v2/users/oidc/callback?redirect=%2Fworkspaces",
                                         fresh_jar, None, "amy", "12345")
        st_new, amy_new = A.me(fresh, base)
        persisted = A.psql(A.DSN_BASE + f"/{coder_db}?sslmode=disable",
                           f"SELECT login_type FROM users WHERE id='{amy}'")
        record("C1-candidate-oidc-login-same-uuid", st_new == 200 and amy_new.get("id") == amy and persisted == "oidc",
               {"status": st_new, "uuid": amy_new.get("id"), "login_type": persisted})

        st, after_ws = get_workspace(base, aws, opener=fresh)
        stp, after_params = get_params(base, abuild, opener=fresh)
        after_a = ws_view(after_ws, after_params)
        record("C1-workspace-owner-template-unchanged",
               st == 200 and after_a["id"] == baseline["workspace_a"]["id"] and
               after_a["owner_id"] == amy and
               after_a["template_id"] == baseline["workspace_a"]["template_id"] and
               after_a["template_version_id"] == baseline["workspace_a"]["template_version_id"],
               {"before": baseline["workspace_a"], "after": after_a})
        record("C1-parameters-unchanged", after_a["params"] == baseline["workspace_a"]["params"],
               {"before": baseline["workspace_a"]["params"], "after": after_a["params"]})
        after_policy = policy_snapshot()
        record("C1-policy-chain-unchanged", after_policy == baseline["policy"],
               {"tables_equal": after_policy == baseline["policy"]})

        # B unaffected and compared against its own baseline.
        ben_jar = A.new_jar()
        ben_op = A.CLIENT.opener(ben_jar)
        A.http("POST", base + "/api/v2/users/login", json_body={"email": ben_email, "password": "ValidPassw0rd!"}, opener=ben_op)
        st_b, ben_me = A.me(ben_op, base)
        st_bws, bws_json = get_workspace(base, bws, opener=ben_op)
        st_bp, bparams = get_params(base, bbuild, opener=ben_op)
        after_b = ws_view(bws_json, bparams)
        record("C1-control-account-unaffected", st_b == 200 and ben_me.get("id") == ben and
               st_bws == 200 and after_b == baseline["workspace_b"],
               {"ben_me": st_b, "before": baseline["workspace_b"], "after": after_b})
        count = A.psql(A.DSN_BASE + f"/{coder_db}?sslmode=disable",
                       f"SELECT count(*) FROM users WHERE email='{reserved}'")
        record("C1-no-duplicate-account", count.strip() == "1", {"users_with_reserved_email": count})
        after = {"workspace_a": after_a, "workspace_b": after_b, "policy": after_policy}
        (A.OUT / "after.json").write_text(json.dumps(after, indent=2))
        os.chmod(A.OUT / "after.json", 0o600)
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
        if kc.poll() is None:
            kc.terminate()
            try:
                kc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                kc.kill(); kc.wait()


DBS = []


def main():
    rc = 0
    error = None
    try:
        rc = run()
    except BaseException as exc:  # preserve the original failure
        error = exc
    failures = A.cleanup_databases(DBS)
    if error is not None:
        raise error
    return 1 if failures else rc


if __name__ == "__main__":
    sys.exit(main())

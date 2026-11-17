#!/usr/bin/env python3
"""A1 official-API bootstrap through private loopback tunnels; dry-run default.

The realm step resolves the realm/Coder startup dependency. The users step calls
the frozen W2 identity helper, creates a short-lived scoped read token and emits
real UUID/Secret/zero-budget inputs. It neither publishes templates nor deletes
accounts on failure. After any partial failure, inspect checkpoints before retry.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.parse import urlencode
import uuid

import yaml


def private_write(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(value)


@contextmanager
def tunnel(ns, service, remote, bundle):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
    logpath = bundle / "private" / ("tunnel-" + str(port) + ".log")
    with logpath.open("xb") as log:
        logpath.chmod(0o600)
        p = subprocess.Popen(["kubectl", "-n", ns, "port-forward", "--address", "127.0.0.1", "service/" + service, f"{port}:{remote}"], env=env, stdout=log, stderr=log)
    try:
        for _ in range(100):
            if p.poll() is not None:
                raise RuntimeError("private tunnel exited; inspect its private log")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.3):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("private tunnel readiness timeout")
        yield "http://127.0.0.1:" + str(port)
    finally:
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill(); p.wait(timeout=5)


def uid(value):
    u = uuid.UUID(value)
    if u.version != 4 or str(u) != value:
        raise ValueError("expected canonical, real UUIDv4")
    return value


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle", required=True, type=Path)
    ap.add_argument("--step", required=True, choices=("realm", "users"))
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--resume-owner-created", action="store_true",
                    help="resume only before the identity helper has ever started")
    a = ap.parse_args()
    b = a.bundle.resolve()
    if not a.execute:
        print(json.dumps({"mode": "dry-run", "step": a.step, "public_admin_path": False,
                          "workspaces": False, "expected": "realm only" if a.step == "realm" else "maintenance owner + 2 OIDC users + 24h exact RO token + zero-quota SQL"}))
        return
    if not (b / "evidence/host-executed.json").exists():
        raise SystemExit("approved host phase not recorded; refusing bootstrap")
    # Do not resume partially completed account creation by guessing.
    marker = b / "private" / ("bootstrap-" + a.step + "-started.json")
    if a.resume_owner_created:
        if a.step != "users" or not marker.exists() or not (b / "private/coder-first-user.json").exists() or (b / "private/worker-bootstrap.log").exists():
            raise SystemExit("owner-only resume checkpoint does not match; refusing")
        private_write(b / "private/bootstrap-users-resume-owner-created.json", '{"resume_owner_created":true}\n')
    else:
        private_write(marker, json.dumps({"step": a.step, "started": True}) + "\n")
    inputs = json.loads((b / "private/a1-inputs.json").read_text())
    cfg = yaml.safe_load((b / "cluster-inputs.yaml").read_text())
    sys.path.insert(0, str(b / "tools/identity"))
    import httpclient
    client = httpclient.Client()

    def call(method, url, body=None, token=None, scheme="coder", statuses=(200,), ctype=None):
        st, data = client.request(method, url, body, token, ctype=ctype, scheme=scheme)
        if st not in statuses:
            # Only status and path, never server bodies, token, password, code,
            # Cookie or state values in a terminal or public report.
            raise RuntimeError("bootstrap API failed: " + method + " " + url.split("?", 1)[0] + " status=" + str(st))
        return json.loads(data) if data else {}

    with tunnel("lab-idp-candidate", "keycloak", 8080, b) as idp:
        client.allow(idp)
        form = urlencode({"client_id": "admin-cli", "grant_type": "password", "username": inputs["idp_admin_username"], "password": inputs["idp_admin_password"]}).encode()
        admin = call("POST", idp + "/realms/master/protocol/openid-connect/token", form, ctype="application/x-www-form-urlencoded")["access_token"]
        if a.step == "realm":
            realm = {"realm": "lab-candidate", "enabled": True, "internationalizationEnabled": True,
                     "supportedLocales": ["zh-CN", "en"], "defaultLocale": "zh-CN", "passwordPolicy": "length(5)",
                     "registrationAllowed": False, "resetPasswordAllowed": True, "loginWithEmailAllowed": True,
                     "duplicateEmailsAllowed": False, "attributes": {"lab_candidate": "r8-candidate"}}
            call("POST", idp + "/admin/realms", realm, admin, "bearer", (201,))
            actual = call("GET", idp + "/admin/realms/lab-candidate", token=admin, scheme="bearer")
            assert all(actual.get(k) == v for k, v in realm.items() if k not in ("attributes", "supportedLocales"))
            assert set(actual["supportedLocales"]) == {"zh-CN", "en"}
            assert actual.get("attributes", {}).get("lab_candidate") == "r8-candidate"
            private_write(b / "evidence/realm-created.json", json.dumps({"created": True, "realm": "lab-candidate", "five_char_policy": True, "locale": "zh-CN"}) + "\n")
            print("candidate realm created and read back; no Coder users created")
            return
        with tunnel("lab-coder-official", "coder", 3000, b) as coder:
            client.allow(coder)
            st, _ = client.request("GET", coder + "/api/v2/users/first")
            if a.resume_owner_created:
                if st != 200:
                    raise RuntimeError("owner-only checkpoint exists but first-user probe differs")
                first = json.loads((b / "private/coder-first-user.json").read_text())
            else:
                if st != 404:
                    raise RuntimeError("Coder already initialized or not ready; refuse first-user replay")
                first = call("POST", coder + "/api/v2/users/first", {"email": inputs["coder_owner_email"], "username": inputs["coder_owner_username"], "password": inputs["coder_owner_password"], "name": "Candidate Maintenance"}, statuses=(201,))
            uid(first["user_id"]); uid(first["organization_id"])
            if not a.resume_owner_created:
                private_write(b / "private/coder-first-user.json", json.dumps(first, indent=2) + "\n")
            owner = call("POST", coder + "/api/v2/users/login", {"email": inputs["coder_owner_email"], "password": inputs["coder_owner_password"]}, statuses=(201,))["session_token"]
            assert call("GET", coder + "/api/v2/users/me", token=owner)["id"] == first["user_id"]
            env = {**os.environ, "IDP_ADMIN_TOKEN": admin, "CODER_ADMIN_TOKEN": owner,
                   "LAB_IDP_MEMBER_PASSWORD": inputs["passwords"]["member"], "LAB_IDP_ADMIN_PASSWORD": inputs["passwords"]["admin"],
                   "LAB_IDP_CLIENT_SECRET": inputs["client_secret"]}
            logpath = b / "private/worker-bootstrap.log"
            with logpath.open("xb") as log:
                logpath.chmod(0o600)
                subprocess.run([sys.executable, str(b / "tools/identity/bootstrap_identities.py"), str(b / "cluster-inputs.yaml"), "--coder-url", coder, "--idp-url", idp, "--org-id", first["organization_id"], "--secret-out", str(b / "private/identity/client-secret"), "--apply"], env=env, stdout=log, stderr=log, check=True, timeout=180)
            result = json.loads((b / "private/identity/bootstrap-result.json").read_text())
            users = {u["alias"]: u for u in result["users"]}
            assert set(users) == {"member", "admin"}
            for alias, u in users.items():
                uid(u["coder_user_id"])
                actual = call("GET", coder + "/api/v2/users/" + u["coder_user_id"], token=owner)
                role_names = {r if isinstance(r, str) else r["name"] for r in actual.get("roles", [])}
                assert actual["id"] == u["coder_user_id"] and actual["login_type"] == "oidc" and "owner" not in role_names
            assert len({first["user_id"], users["member"]["coder_user_id"], users["admin"]["coder_user_id"]}) == 3
            scopes = ["workspace:read", "template:read", "user:read"]
            read = call("POST", coder + "/api/v2/users/" + first["user_id"] + "/keys/tokens", {"token_name": "a1-policy-ro", "lifetime": 24 * 3600 * 1_000_000_000, "scopes": scopes}, owner, statuses=(201,))
            assert call("GET", coder + "/api/v2/users/me", token=read["key"])["id"] == first["user_id"]
            dynamic = [{"apiVersion": "v1", "kind": "Secret", "metadata": {"namespace": "lab-policy", "name": name}, "type": "Opaque", "stringData": {key: value}}
                       for name, key, value in (("lab-policy-coder-read", "token", read["key"]), ("lab-policy-bootstrap", "admin_uuid", users["admin"]["coder_user_id"]))]
            private_write(b / "private/dynamic-secrets.yaml", yaml.safe_dump_all(dynamic, sort_keys=False))
            # These are new candidate subjects only. Never map legacy identities,
            # mark Home READY or insert a grant/binding/reservation.
            sql = ["BEGIN;"]
            for ident in cfg["identities"]:
                u = users[ident["alias"]]["coder_user_id"]
                username = ident["username"]
                assert username in ("r8-member", "r8-admin")
                sql += [f"INSERT INTO subjects(coder_user_id,username,display_name,tier,is_admin,status) VALUES ('{u}','{username}','','basic',false,'active') ON CONFLICT(coder_user_id) DO UPDATE SET username=EXCLUDED.username;",
                        f"INSERT INTO budgets(coder_user_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,max_workspaces,scratch_bytes,home_bytes) VALUES ('{u}',0,0,0,0,0,0,0) ON CONFLICT(coder_user_id) DO UPDATE SET cpu_millicores=0,memory_bytes=0,gpu_standard=0,gpu_premium=0,max_workspaces=0,scratch_bytes=0,home_bytes=0;",
                        f"INSERT INTO ledger(coder_user_id) VALUES ('{u}') ON CONFLICT DO NOTHING;",
                        f"INSERT INTO homes(coder_user_id,status) VALUES ('{u}','NOT_CONFIGURED') ON CONFLICT DO NOTHING;"]
            sql += ["UPDATE resource_pools SET open=false,closed_reason='基础身份阶段，计算工作区尚未开放' WHERE id IN ('cpu','gpu-standard','gpu-premium');", "COMMIT;"]
            private_write(b / "private/zero-budgets.sql", "\n".join(sql) + "\n")
            private_write(b / "evidence/identity-created.json", json.dumps({"users": result["users"], "organization_id": first["organization_id"], "maintenance_owner_id": first["user_id"], "policy_read_scopes": scopes, "read_token_lifetime_hours": 24, "zero_budget_sql_executed": False}, indent=2) + "\n")
            print("two official OIDC identities and 24h read token prepared; switch Coder to OIDC-only, then initialize zero budgets before browser handoff")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit("bootstrap helper failed (exit " + str(exc.returncode) + "); inspect private checkpoint/log; do not blindly replay")

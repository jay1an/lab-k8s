#!/usr/bin/env python3
"""Initialize the new IdP realm/client and two OIDC-only candidates.

Order: IdP bootstrap admin token -> realm/client (unique, readback checked) ->
verified 5-char users -> Coder owner token -> login_type=oidc users; only then
write the private client secret and switch Coder to OIDC-only. Dry-run default.
Existing realm/client conflicts fail closed; a repeat run never overwrites a
usable secret file.
"""
import argparse
import json
import os
import re
import secrets
import string
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import httpclient


def safe_username(value):
    return re.fullmatch(r"[a-z][a-z0-9-]{2,63}", value) is not None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config", type=Path)
    ap.add_argument("--coder-url", required=True)
    ap.add_argument("--idp-url", required=True)
    ap.add_argument("--org-id", required=True)
    ap.add_argument("--secret-out", type=Path, required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    cfg = yaml.safe_load(args.config.read_text())
    idp = cfg["idp"]
    realm = idp["realm"]
    identities = cfg["identities"]
    if len(identities) != 2:
        sys.exit("exactly two identities are required")
    passwords = {}
    for ident in identities:
        key = "LAB_IDP_" + ident["alias"].upper() + "_PASSWORD"
        passwords[ident["alias"]] = os.environ.get(key, "")
        if args.apply and len(passwords[ident["alias"]]) != 5:
            sys.exit(key + " must be exactly 5 characters")
        if not safe_username(ident["username"]):
            sys.exit("unsafe username " + ident["username"])
    plan = {"realm": realm, "issuer": idp["issuer"], "client_id": idp["client_id"],
            "redirect_uri": idp["redirect_uri"],
            "post_logout_redirect_uri": cfg["coder"]["access_url"] + "/lab/signed-out",
            "users": [{"alias": i["alias"], "username": i["username"], "email": i["email"],
                       "lab_admin": i["lab_admin"], "password_len": len(passwords[i["alias"]])}
                      for i in identities],
            "secret_out": str(args.secret_out), "order": [
                "start PG/IdP; obtain IDP_ADMIN_TOKEN from Secret",
                "create realm/client/users",
                "bootstrap Coder owner privately; obtain CODER_ADMIN_TOKEN",
                "create OIDC Coder users; mint RO token; restart Coder OIDC-only",
                "write client secret after success; project into Coder Secret"]}
    print(json.dumps({"mode": "apply" if args.apply else "dry-run", **plan}, indent=2))
    if not args.apply:
        return 0
    if args.secret_out.exists():
        sys.exit("secret file already exists; refusing to overwrite: " + str(args.secret_out))
    idp_admin = os.environ.get("IDP_ADMIN_TOKEN")
    coder_admin = os.environ.get("CODER_ADMIN_TOKEN")
    if not idp_admin or not coder_admin:
        sys.exit("IDP_ADMIN_TOKEN and CODER_ADMIN_TOKEN are required for --apply")
    client = httpclient.Client()
    try:
        client.allow(args.idp_url); client.allow(args.coder_url)
    except httpclient.Refused as exc:
        sys.exit("invalid management origin: " + str(exc))
    client_secret = os.environ.get("LAB_IDP_CLIENT_SECRET") or "".join(
        secrets.choice(string.ascii_letters + string.digits) for _ in range(48))
    marker = "r8-candidate"
    realm_body = {"realm": realm, "enabled": True, "internationalizationEnabled": True,
                  "supportedLocales": ["zh-CN", "en"], "defaultLocale": "zh-CN",
                  "passwordPolicy": "length(5)", "registrationAllowed": False,
                  "resetPasswordAllowed": True, "loginWithEmailAllowed": True,
                  "duplicateEmailsAllowed": False, "attributes": {"lab_candidate": marker}}
    st, body = client.request("POST", args.idp_url + "/admin/realms", realm_body, idp_admin, scheme="bearer")
    if st == 409:
        st2, current = client.request("GET", args.idp_url + f"/admin/realms/{realm}", token=idp_admin, scheme="bearer")
        parsed = json.loads(current) if st2 == 200 else {}
        if (parsed.get("attributes") or {}).get("lab_candidate") != marker or \
           parsed.get("passwordPolicy") != "length(5)" or parsed.get("defaultLocale") != "zh-CN":
            sys.exit("realm already exists with a different configuration; refusing")
    elif st != 201:
        print("realm create failed", st, body[:160], file=sys.stderr); return 1
    client_body = {"clientId": idp["client_id"], "secret": client_secret, "enabled": True,
                   "publicClient": False, "standardFlowEnabled": True,
                   "directAccessGrantsEnabled": False, "redirectUris": [idp["redirect_uri"]],
                   "attributes": {"post.logout.redirect.uris": cfg["coder"]["access_url"] + "/lab/signed-out"}}
    st, body = client.request("POST", args.idp_url + f"/admin/realms/{realm}/clients", client_body, idp_admin, scheme="bearer")
    if st == 409:
        st2, current = client.request("GET", args.idp_url + f"/admin/realms/{realm}/clients?clientId={idp["client_id"]}", token=idp_admin, scheme="bearer")
        parsed = json.loads(current) if st2 == 200 else []
        if not parsed:
            sys.exit("client exists but cannot be read back; refusing")
        found = parsed[0]
        if found.get("redirectUris") != [idp["redirect_uri"]] or \
           (found.get("attributes") or {}).get("post.logout.redirect.uris") != cfg["coder"]["access_url"] + "/lab/signed-out":
            sys.exit("client exists with different redirect/logout configuration; refusing")
        # The admin API never returns the secret, so reuse cannot verify it.
        sys.exit("client already exists; secret cannot be verified, refusing to overwrite")
    elif st != 201:
        print("client create failed", st, body[:160], file=sys.stderr); return 1
    results = []
    for ident in identities:
        user_body = {"username": ident["username"], "email": ident["email"], "emailVerified": True,
                     "enabled": True, "firstName": ident["username"], "lastName": "Candidate",
                     "credentials": [{"type": "password", "value": passwords[ident["alias"]],
                                      "temporary": False}]}
        st, body = client.request("POST", args.idp_url + f"/admin/realms/{realm}/users", user_body, idp_admin, scheme="bearer")
        if st == 409:
            st2, current = client.request("GET", args.idp_url + f"/admin/realms/{realm}/users?username={ident["username"]}&exact=true", token=idp_admin, scheme="bearer")
            parsed = json.loads(current) if st2 == 200 else []
            if not parsed or parsed[0].get("email") != ident["email"] or parsed[0].get("emailVerified") is not True:
                sys.exit("IdP user exists but does not match the candidate identity; refusing")
        elif st != 201:
            print("idp user failed", ident["alias"], st, body[:160], file=sys.stderr); return 1
        st, body = client.request("POST", args.coder_url + "/api/v2/users",
                                  {"username": ident["username"], "email": ident["email"],
                                   "login_type": "oidc", "organization_ids": [args.org_id]}, coder_admin)
        if st != 201:
            print("coder user failed", ident["alias"], st, body[:160], file=sys.stderr); return 1
        user = json.loads(body)
        results.append({"alias": ident["alias"], "coder_user_id": user["id"],
                        "login_type": user.get("login_type"), "lab_admin": ident["lab_admin"]})
    args.secret_out.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(args.secret_out.parent, 0o700)
    args.secret_out.write_text(client_secret)
    os.chmod(args.secret_out, 0o600)
    (args.secret_out.parent / "bootstrap-result.json").write_text(json.dumps({"users": results}, indent=2))
    os.chmod(args.secret_out.parent / "bootstrap-result.json", 0o600)
    print(json.dumps({"users": results}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

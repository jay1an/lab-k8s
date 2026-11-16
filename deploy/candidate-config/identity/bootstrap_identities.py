#!/usr/bin/env python3
"""Initialize the new IdP realm/client and two OIDC-only candidates.

Order: IdP bootstrap admin token -> realm/client/users (5-char, verified) ->
Coder users with login_type=oidc via the private owner token. The Coder owner
password is used only for this private bootstrap; the final Coder runs OIDC-only.
Dry-run is the default and needs no tokens.
"""
import argparse
import json
import os
import re
import secrets
import string
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml


def call(base, method, path, body=None, token=None):
    req = urllib.request.Request(base.rstrip("/") + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + token if token else ""})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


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
        value = os.environ.get(key, "")
        if args.apply and len(value) != 5:
            sys.exit(key + " must be exactly 5 characters")
        passwords[ident["alias"]] = value
        if not safe_username(ident["username"]):
            sys.exit("unsafe username " + ident["username"])
    plan = {"realm": realm, "issuer": idp["issuer"], "client_id": idp["client_id"],
            "redirect_uri": idp["redirect_uri"], "post_logout_redirect_uri": cfg["coder"]["access_url"] + "/lab/signed-out",
            "users": [{"alias": i["alias"], "username": i["username"], "email": i["email"],
                       "lab_admin": i["lab_admin"], "password_len": len(passwords[i["alias"]])} for i in identities],
            "secret_out": str(args.secret_out), "coder_url": args.coder_url}
    print(json.dumps({"mode": "apply" if args.apply else "dry-run", **plan}, indent=2))
    if not args.apply:
        return 0
    idp_admin = os.environ.get("IDP_ADMIN_TOKEN")
    coder_admin = os.environ.get("CODER_ADMIN_TOKEN")
    if not idp_admin or not coder_admin:
        sys.exit("IDP_ADMIN_TOKEN and CODER_ADMIN_TOKEN are required for --apply")
    client_secret = os.environ.get("LAB_IDP_CLIENT_SECRET") or "".join(
        secrets.choice(string.ascii_letters + string.digits) for _ in range(48))
    args.secret_out.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(args.secret_out.parent, 0o700)
    args.secret_out.write_text(client_secret)
    os.chmod(args.secret_out, 0o600)
    realm_body = {"realm": realm, "enabled": True,
                  "internationalizationEnabled": True,
                  "supportedLocales": ["zh-CN", "en"], "defaultLocale": "zh-CN",
                  "passwordPolicy": "length(5)", "registrationAllowed": False,
                  "resetPasswordAllowed": True, "loginWithEmailAllowed": True,
                  "duplicateEmailsAllowed": False}
    st, body = call(args.idp_url, "POST", "/admin/realms", realm_body, idp_admin)
    if st not in (201, 409):
        print("realm create failed", st, body[:160], file=sys.stderr); return 1
    client_body = {"clientId": idp["client_id"], "secret": client_secret, "enabled": True,
                   "publicClient": False, "standardFlowEnabled": True,
                   "directAccessGrantsEnabled": False,
                   "redirectUris": [idp["redirect_uri"]],
                   "attributes": {"post.logout.redirect.uris": cfg["coder"]["access_url"] + "/lab/signed-out"}}
    st, body = call(args.idp_url, "POST", f"/admin/realms/{realm}/clients", client_body, idp_admin)
    if st not in (201, 409):
        print("client create failed", st, body[:160], file=sys.stderr); return 1
    results = []
    for ident in identities:
        user_body = {"username": ident["username"], "email": ident["email"],
                     "emailVerified": True, "enabled": True, "firstName": ident["username"],
                     "lastName": "Candidate",
                     "credentials": [{"type": "password", "value": passwords[ident["alias"]],
                                      "temporary": False}]}
        st, body = call(args.idp_url, "POST", f"/admin/realms/{realm}/users", user_body, idp_admin)
        if st not in (201, 409):
            print("idp user failed", ident["alias"], st, body[:160], file=sys.stderr); return 1
        st, body = call(args.coder_url, "POST", "/api/v2/users",
                        {"username": ident["username"], "email": ident["email"],
                         "login_type": "oidc", "organization_ids": [args.org_id]}, coder_admin)
        if st != 201:
            print("coder user failed", ident["alias"], st, body[:160], file=sys.stderr); return 1
        user = json.loads(body)
        results.append({"alias": ident["alias"], "coder_user_id": user["id"],
                        "login_type": user.get("login_type"), "lab_admin": ident["lab_admin"]})
    (args.secret_out.parent / "bootstrap-result.json").write_text(json.dumps({"users": results}, indent=2))
    os.chmod(args.secret_out.parent / "bootstrap-result.json", 0o600)
    print(json.dumps({"users": results}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

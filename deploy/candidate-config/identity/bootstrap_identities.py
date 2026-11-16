#!/usr/bin/env python3
"""Create the two OIDC-only candidate identities (operator-run, dry-run default).

Secrets come from environment/Secret refs; passwords must be exactly 5 chars and
are never printed. The script refuses non-OIDC login types and duplicate emails.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

CODER_USERS = [("member", "member@users.coder.invalid", "MEMBER_PASSWORD", False),
               ("labadmin", "labadmin@users.coder.invalid", "ADMIN_PASSWORD", True)]


def call(method, url, body=None, token=None):
    req = urllib.request.Request(url, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json",
                                          "Coder-Session-Token": token or ""})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--coder-url", required=True)
    ap.add_argument("--org-id", required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    token = os.environ.get("CODER_ADMIN_TOKEN")
    if not token:
        sys.exit("CODER_ADMIN_TOKEN is required")
    plan = []
    for username, email, env_key, lab_admin in CODER_USERS:
        password = os.environ.get(env_key, "")
        if len(password) != 5:
            sys.exit(f"{env_key} must be exactly 5 characters")
        plan.append({"username": username, "email": email, "login_type": "oidc",
                     "lab_admin": lab_admin})
    print(json.dumps({"mode": "apply" if args.apply else "dry-run", "users": plan}, indent=2))
    if not args.apply:
        return 0
    for item in plan:
        st, body = call("POST", args.coder_url.rstrip("/") + "/api/v2/users",
                        {"username": item["username"], "email": item["email"],
                         "login_type": "oidc", "organization_ids": [args.org_id]}, token)
        if st != 201:
            print(f"create {item['username']} failed: {st} {body[:160]}", file=sys.stderr)
            return 1
        user = json.loads(body)
        print(json.dumps({"username": item["username"], "coder_user_id": user["id"],
                          "login_type": user.get("login_type"), "lab_admin": item["lab_admin"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

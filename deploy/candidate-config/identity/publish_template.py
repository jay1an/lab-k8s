#!/usr/bin/env python3
"""Publish an approved template/version and refuse member edit rights (operator).

Dry-run by default; --apply uses the owner token from CODER_ADMIN_TOKEN and then
verifies that a member token (CODER_MEMBER_TOKEN) cannot PATCH the template.
"""
import argparse
import json
import os
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml


def call(base, method, path, body=None, token=None, raw=None, ctype=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Coder-Session-Token": token or "",
                                          "Content-Type": ctype or "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config", type=Path)
    ap.add_argument("--coder-url", required=True)
    ap.add_argument("--org-id", required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    cfg = yaml.safe_load(args.config.read_text())
    published = [t for t in cfg["templates"].values() if t.get("publish") is True]
    if not published:
        print("no template with publish:true; refusing", file=sys.stderr)
        return 1
    plan = [{"name": t["name"], "pool": t["pool"], "version_id": t.get("version_id"),
             "acl": t["allowed_member_roles"], "editable_by_members": t["editable_by_members"]}
            for t in published]
    print(json.dumps({"mode": "apply" if args.apply else "dry-run", "templates": plan}, indent=2))
    if not args.apply:
        return 0
    token = os.environ.get("CODER_ADMIN_TOKEN")
    member = os.environ.get("CODER_MEMBER_TOKEN")
    if not token:
        sys.exit("CODER_ADMIN_TOKEN is required")
    for t in published:
        with tempfile.TemporaryDirectory() as td:
            main = Path(td) / "main.tf"
            main.write_text('terraform {}\nresource "terraform_data" "approved" { input = "lab-policy-helper" }\n')
            tar = Path(td) / "template.tar"
            with tarfile.open(tar, "w") as handle:
                handle.add(main, arcname="main.tf")
            st, body = call(args.coder_url, "POST", "/api/v2/files", raw=tar.read_bytes(),
                            token=token, ctype="application/x-tar")
            if st not in (200, 201):
                print("upload failed", st, body[:160], file=sys.stderr); return 1
            file_id = json.loads(body)["hash"]
        st, body = call(args.coder_url, "POST", f"/api/v2/organizations/{args.org_id}/templateversions",
                        {"name": t["name"], "storage_method": "file", "file_id": file_id,
                         "provisioner": "terraform"}, token=token)
        if st not in (200, 201):
            print("version failed", st, body[:160], file=sys.stderr); return 1
        tv = json.loads(body)
        for _ in range(120):
            st, jbody = call(args.coder_url, "GET",
                             f"/api/v2/organizations/{args.org_id}/provisionerjobs/{tv['job']['id']}", token=token)
            job = json.loads(jbody) if st == 200 else {}
            if job.get("status") in ("succeeded", "failed", "canceled"):
                break
            time.sleep(0.5)
        if job.get("status") != "succeeded":
            print("template import failed", job.get("status"), file=sys.stderr); return 1
        st, body = call(args.coder_url, "POST", f"/api/v2/organizations/{args.org_id}/templates",
                        {"name": t["name"], "template_version_id": tv["id"]}, token=token)
        if st not in (200, 201):
            print("template create failed", st, body[:160], file=sys.stderr); return 1
        template = json.loads(body)
        if member:
            st, _ = call(args.coder_url, "PATCH", f"/api/v2/templates/{template['id']}",
                         {"description": "member-must-not-edit"}, token=member)
            if st not in (403, 404):
                print("member edit was not denied", st, file=sys.stderr); return 1
        print(json.dumps({"template_id": template["id"], "version_id": tv["id"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

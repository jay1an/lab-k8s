#!/usr/bin/env python3
"""Publish the real coder-pilot workspace template (operator-run, dry-run default).

Packages deploy/coder-pilot/workspace (main.tf, check-gate.sh, lockfile and
dependencies), verifies the real helper/kubernetes/external wiring, uploads the
exact tar, reads back template/version IDs, and proves a member cannot edit it.
"""
import argparse
import hashlib
import json
import os
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_TEMPLATE = ROOT / "deploy" / "coder-pilot" / "workspace"
REQUIRED_TF = ["hashicorp/kubernetes", "hashicorp/external",
               "data \"external\" \"lab_policy_admit\"", "lab-policy-helper",
               "personal_homes"]


CLIENT = None


def call(base, method, path, body=None, token=None, raw=None, ctype=None):
    return CLIENT.request(method, base.rstrip("/") + path, body=raw if raw is not None else body,
                          token=token, ctype=ctype)


def pack(template_dir, outdir):
    main = (template_dir / "main.tf").read_text()
    missing = [needle for needle in REQUIRED_TF if needle not in main]
    if missing:
        raise SystemExit("template is missing required wiring: " + ", ".join(missing))
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / "workspace-template.tar"
    with tarfile.open(out, "w") as tar:
        for path in sorted(template_dir.rglob("*")):
            if ".terraform" in path.parts or path.suffix in (".tfstate", ".tfstate.backup"):
                continue
            tar.add(path, arcname=str(path.relative_to(template_dir)))
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    return out, digest, sorted(str(p.relative_to(template_dir)) for p in template_dir.rglob("*") if p.is_file())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config", type=Path)
    ap.add_argument("--coder-url", required=True)
    ap.add_argument("--org-id", required=True)
    ap.add_argument("--template-dir", type=Path, default=None)
    ap.add_argument("--helper", default="/opt/lab/runtime/bin/lab-policy-helper")
    ap.add_argument("--outdir", type=Path, required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--source-root", type=Path, default=None)
    args = ap.parse_args()
    global CLIENT, ROOT
    if args.source_root is not None:
        ROOT = args.source_root.resolve()
    if not (ROOT / "services" / "lab-policy").exists():
        sys.exit("source root does not look like the candidate checkout: " + str(ROOT))
    CLIENT = __import__("httpclient").Client()
    CLIENT.allow(args.coder_url)
    cfg = yaml.safe_load(args.config.read_text())
    if args.template_dir is None:
        args.template_dir = ROOT / "deploy" / "coder-pilot" / "workspace"
    published = [t for t in cfg["templates"].values() if t.get("publish") is True]
    if not published:
        print("no template with publish:true; refusing", file=sys.stderr)
        return 1
    tar, digest, files = pack(args.template_dir, args.outdir)
    args.outdir.mkdir(parents=True, exist_ok=True)
    os.chmod(args.outdir, 0o700)
    plan = {"mode": "apply" if args.apply else "dry-run", "template_dir": str(args.template_dir),
            "tar": str(tar), "sha256": digest, "files": files, "helper": args.helper,
            "templates": [{"name": t["name"], "pool": t["pool"], "version_id": t.get("version_id"),
                           "acl": t["allowed_member_roles"],
                           "editable_by_members": t["editable_by_members"]} for t in published]}
    (args.outdir / "template-plan.json").write_text(json.dumps(plan, indent=2))
    os.chmod(args.outdir / "template-plan.json", 0o600)
    print(json.dumps(plan, indent=2))
    if not args.apply:
        return 0
    token = os.environ.get("CODER_ADMIN_TOKEN")
    member = os.environ.get("CODER_MEMBER_TOKEN")
    if not token or not member:
        sys.exit("CODER_ADMIN_TOKEN and CODER_MEMBER_TOKEN are required for --apply")
    st, body = call(args.coder_url, "POST", "/api/v2/files", raw=tar.read_bytes(),
                    token=token, ctype="application/x-tar")
    if st not in (200, 201):
        print("upload failed", st, body[:160], file=sys.stderr); return 1
    file_id = json.loads(body)["hash"]
    st, body = call(args.coder_url, "POST", f"/api/v2/organizations/{args.org_id}/templateversions",
                    {"name": published[0]["name"], "storage_method": "file", "file_id": file_id,
                     "provisioner": "terraform",
                     "user_variable_values": [{"name": "lab_policy_helper", "value": args.helper}]},
                    token=token)
    if st not in (200, 201):
        print("version failed", st, body[:200], file=sys.stderr); return 1
    tv = json.loads(body)
    job = {}
    for _ in range(240):
        st, jbody = call(args.coder_url, "GET",
                         f"/api/v2/organizations/{args.org_id}/provisionerjobs/{tv['job']['id']}", token=token)
        job = json.loads(jbody) if st == 200 else {}
        if job.get("status") in ("succeeded", "failed", "canceled"):
            break
        time.sleep(0.5)
    if job.get("status") != "succeeded":
        print("template import failed", job.get("status"), str(job.get("error"))[:200], file=sys.stderr)
        return 1
    st, body = call(args.coder_url, "POST", f"/api/v2/organizations/{args.org_id}/templates",
                    {"name": published[0]["name"], "template_version_id": tv['id']}, token=token)
    if st not in (200, 201):
        print("template create failed", st, body[:160], file=sys.stderr); return 1
    template = json.loads(body)
    st, vbody = call(args.coder_url, "GET", f"/api/v2/templateversions/{tv['id']}", token=token)
    if st != 200:
        print("template version readback failed", st, file=sys.stderr); return 1
    version = json.loads(vbody)
    before = json.loads(call(args.coder_url, "GET", f"/api/v2/templates/{template['id']}", token=token)[1])
    st, detail = call(args.coder_url, "PATCH", f"/api/v2/templates/{template['id']}",
                      {"description": "member-must-not-edit"}, token=member)
    after = json.loads(call(args.coder_url, "GET", f"/api/v2/templates/{template['id']}", token=token)[1])
    denied = st in (403, 404)
    if st == 500:
        try:
            parsed = json.loads(detail)
            denied = parsed.get("detail") == "execute transaction: update template metadata: unauthorized: rbac: forbidden"
        except Exception:
            denied = False
    if not denied or before.get("description") != after.get("description"):
        print("member edit was not denied or data changed", st, detail[:160], file=sys.stderr)
        return 1
    result = {"template_id": template['id'], "version_id": tv['id'],
              "template_version_job": job.get("status"), "member_edit": st,
              "description_unchanged": before.get("description") == after.get("description"),
              "tar_sha256": digest}
    (args.outdir / "template-result.json").write_text(json.dumps(result, indent=2))
    os.chmod(args.outdir / "template-result.json", 0o600)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())

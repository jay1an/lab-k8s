#!/usr/bin/env python3
"""Publish the trusted workspace template (dry-run by default, operator-run).

Packages deploy/coder-pilot/workspace, verifies the helper/kubernetes/external
wiring, uploads the exact tar, creates a template version with the selected
profile variables, waits for the provisioner job, creates the template without
the everyone group, applies the member ACL, and reads back official IDs.
"""
import argparse
import hashlib
import json
import os
import sys
import tarfile
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_TEMPLATE = ROOT / "deploy" / "coder-pilot" / "workspace"
REQUIRED_TF = ["hashicorp/kubernetes", "hashicorp/external",
               'data "external" "lab_policy_admit"', "lab-policy-helper", "personal_homes"]

CLIENT = None


def call(base, method, path, body=None, token=None, raw=None, ctype=None):
    return CLIENT.request(method, base.rstrip("/") + path, body=raw if raw is not None else body,
                          token=token, ctype=ctype)


def parse_tfvars(path):
    """Parse the simple key = value tfvars we generate (strings/bools/numbers)."""
    values = {}
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if value.startswith("[") and value.endswith("]"):
            value = value[1:-1]
            items = [v.strip().strip('"') for v in value.split(",") if v.strip()]
            values[key] = json.dumps(items) if key == "alternate_compute_nodes" else ",".join(items)
            continue
        if value.startswith('"') and value.endswith('"'):
            value = value[1:-1]
        values[key] = value
    return values


def variable_values(profile, joint, helper):
    """API user_variable_values are strings; lists/maps are JSON-encoded."""
    out = {name: str(value) for name, value in profile.items()}
    out["lab_policy_helper"] = helper
    catalog_path = os.environ.get("IMAGE_CATALOG")
    if catalog_path:
        catalog = yaml.safe_load(open(catalog_path)) or {}
        out["image_catalog"] = json.dumps({str(k): str(v) for k, v in catalog.items()}, sort_keys=True)
        if os.environ.get("DEFAULT_ENVIRONMENT"):
            out["default_environment"] = os.environ["DEFAULT_ENVIRONMENT"]
    if joint:
        homes = joint.get("personal_homes")
        if homes:
            out["personal_homes"] = json.dumps(homes, sort_keys=True)
        ca_map = joint.get("coder_ca_config_map")
        if ca_map:
            out["coder_ca_config_map"] = ca_map
    return [{"name": name, "value": value} for name, value in sorted(out.items())]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config", type=Path)
    ap.add_argument("--coder-url", required=True)
    ap.add_argument("--org-id", required=True)
    ap.add_argument("--template-dir", type=Path, default=DEFAULT_TEMPLATE)
    ap.add_argument("--helper", default="/opt/lab/runtime/bin/lab-policy-helper")
    ap.add_argument("--var-file", type=Path)
    ap.add_argument("--variants-file", type=Path,
                    help="YAML/JSON with personal_homes and coder_ca_config_map from the joint inputs")
    ap.add_argument("--ca-file", type=Path, help="public CA for the candidate HTTPS endpoint")
    ap.add_argument("--image-catalog", type=Path,
                    help="YAML map of approved environment version -> digest image, sent with the version")
    ap.add_argument("--default-environment", default="", help="approved version preselected in the form")
    ap.add_argument("--revoked", type=Path, help="file listing revoked environment versions that must not be published")
    ap.add_argument("--mode", choices=["acl", "free-gate"], default=None,
                    help="required for --apply: acl (licensed RBAC) or free-gate (org-visible, Policy gate)")
    ap.add_argument("--members", default="", help="comma separated Coder user UUIDs for the template ACL")
    ap.add_argument("--outdir", type=Path, required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--source-root", type=Path, default=None)
    args = ap.parse_args()
    global CLIENT, ROOT
    if args.source_root is not None:
        ROOT = args.source_root.resolve()
    if args.revoked:
        revoked = {str(line).strip() for line in args.revoked.read_text().splitlines() if str(line).strip() and not str(line).startswith("#")}
        if args.default_environment and args.default_environment in revoked:
            print("blocked: the default environment version is revoked", file=sys.stderr)
            return 1
    if args.image_catalog:
        os.environ["IMAGE_CATALOG"] = str(args.image_catalog)
    if args.default_environment:
        os.environ["DEFAULT_ENVIRONMENT"] = args.default_environment
    CLIENT = __import__("httpclient").Client(ca_file=args.ca_file)
    CLIENT.allow(args.coder_url)
    cfg = yaml.safe_load(args.config.read_text())
    published = [t for t in cfg["templates"].values() if t.get("publish") is True]
    if not published:
        print("no template with publish:true; refusing", file=sys.stderr)
        return 1
    profile = parse_tfvars(args.var_file) if args.var_file else {}
    joint = {}
    if args.variants_file:
        joint = yaml.safe_load(args.variants_file.read_text()) or {}
    members = [m.strip() for m in args.members.split(",") if m.strip()]

    tar, digest, files = pack(args.template_dir, args.outdir)
    args.outdir.mkdir(parents=True, exist_ok=True)
    os.chmod(args.outdir, 0o700)
    plan = {"mode": "apply" if args.apply else "dry-run", "template_dir": str(args.template_dir),
            "tar": str(tar), "sha256": digest, "files": files, "helper": args.helper,
            "profile": profile, "joint_inputs": bool(joint), "members": members,
            "templates": [{"name": t["name"], "pool": t["pool"], "version_id": t.get("version_id"),
                           "acl": t.get("allowed_member_roles"),
                           "editable_by_members": t.get("editable_by_members")} for t in published]}
    (args.outdir / "template-plan.json").write_text(json.dumps(plan, indent=2))
    os.chmod(args.outdir / "template-plan.json", 0o600)
    print(json.dumps(plan, indent=2))
    if not args.apply:
        return 0
    if not args.mode:
        sys.exit("--mode acl|free-gate is required for --apply; there is no implicit mode")

    token = os.environ.get("CODER_ADMIN_TOKEN")
    member = os.environ.get("CODER_MEMBER_TOKEN")
    if not token or not member:
        sys.exit("CODER_ADMIN_TOKEN and CODER_MEMBER_TOKEN are required for --apply")

    # Capability check happens before any template write.
    entitled = None
    st, ebody = call(args.coder_url, "GET", "/api/v2/entitlements", token=token)
    if st == 200:
        try:
            features = json.loads(ebody).get("features", {})
            entitled = bool((features.get("template_rbac") or {}).get("enabled"))
        except ValueError:
            entitled = None
    if args.mode == "acl":
        if entitled is not True:
            print("blocked: template RBAC is not entitled on this server; no template write performed", file=sys.stderr)
            return 1
    else:
        print("free-gate mode: template may be visible to organization members; "
              "the Policy gate must reject unapproved owners before any Pod is created", file=sys.stderr)
    st, body = call(args.coder_url, "POST", "/api/v2/files", raw=tar.read_bytes(), token=token, ctype="application/x-tar")
    if st not in (200, 201):
        print("upload failed", st, body[:160], file=sys.stderr); return 1
    file_id = json.loads(body)["hash"]
    st, body = call(args.coder_url, "POST", f"/api/v2/organizations/{args.org_id}/templateversions",
                    {"name": published[0]["name"], "storage_method": "file", "file_id": file_id,
                     "provisioner": "terraform",
                     "user_variable_values": variable_values(profile, joint, args.helper)}, token=token)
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
    # No everyone access by default.
    st, body = call(args.coder_url, "POST", f"/api/v2/organizations/{args.org_id}/templates",
                    {"name": published[0]["name"], "template_version_id": tv["id"],
                     "disable_everyone_group_access": args.mode == "acl"}, token=token)
    if st not in (200, 201):
        print("template create failed", st, body[:160], file=sys.stderr); return 1
    template = json.loads(body)

    acl_status = None
    if args.mode == "acl":
        if len(members) != 2:
            print("acl mode requires exactly two member UUIDs", file=sys.stderr)
            return 1
        acl = {"user_perms": {uuid: "use" for uuid in members}, "group_perms": {}}
        acl_status, acl_body = call(args.coder_url, "PATCH", f"/api/v2/templates/{template['id']}/acl", acl, token=token)
        if acl_status != 200:
            print("template ACL update failed", acl_status, acl_body[:160], file=sys.stderr)
            return 1
        st, rbody = call(args.coder_url, "GET", f"/api/v2/templates/{template['id']}/acl", token=token)
        if st != 200:
            print("template ACL readback failed", st, file=sys.stderr)
            return 1
        acl_doc = json.loads(rbody)
        users = {u.get("id"): u.get("role") for u in acl_doc.get("users", [])}
        groups = acl_doc.get("group") or []
        if set(users) != set(members) or any(role != "use" for role in users.values()) or groups:
            print("template ACL readback does not match the two members", file=sys.stderr)
            return 1

    st, vbody = call(args.coder_url, "GET", f"/api/v2/templateversions/{tv['id']}", token=token)
    if st != 200:
        print("template version readback failed", st, file=sys.stderr); return 1
    version = json.loads(vbody)
    KNOWN_DENIAL = "execute transaction: update template metadata: unauthorized: rbac: forbidden"
    st_before, before_body = call(args.coder_url, "GET", f"/api/v2/templates/{template['id']}", token=token)
    if st_before != 200:
        print("template readback before the member request failed", st_before, file=sys.stderr)
        return 1
    before = json.loads(before_body)
    if before.get("id") != template["id"]:
        print("template readback returned a different object", file=sys.stderr)
        return 1
    st, detail = call(args.coder_url, "PATCH", f"/api/v2/templates/{template['id']}",
                      {"description": "member-must-not-edit"}, token=member)
    denied = st in (403, 404)
    if st == 500:
        try:
            detail_text = json.loads(detail).get("detail", "")
        except ValueError:
            detail_text = ""
        denied = detail_text == KNOWN_DENIAL
    if not denied:
        print("member PATCH was not the known authorization denial:", st, detail[:160], file=sys.stderr)
        return 1
    st_after, after_body = call(args.coder_url, "GET", f"/api/v2/templates/{template['id']}", token=token)
    if st_after != 200:
        print("template readback after the member request failed", st_after, file=sys.stderr)
        return 1
    after = json.loads(after_body)
    if after.get("id") != template["id"]:
        print("template readback after the member request returned a different object", file=sys.stderr)
        return 1
    if before.get("description") != after.get("description") or before.get("name") != after.get("name"):
        print("template fields changed after the denied member request", file=sys.stderr)
        return 1
    result = {"template_id": template["id"], "template_version_id": version.get("id", tv["id"]),
              "environment_version": args.default_environment or None,
              "environment_image": (yaml.safe_load(open(args.image_catalog)) or {}).get(args.default_environment) if args.image_catalog and args.default_environment else None,
              "acl_status": acl_status, "member_edit_denied": denied, "mode": args.mode,
              "template_visible_to_org": args.mode == "free-gate",
              "gate_allowed_owners": members,
              "variable_names": [v["name"] for v in tv.get("user_variable_values", [])]}
    (args.outdir / "publish-result.json").write_text(json.dumps(result, indent=2))
    os.chmod(args.outdir / "publish-result.json", 0o600)
    print(json.dumps({"template_id": result["template_id"], "template_version_id": result["template_version_id"]}))
    return 0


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


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Validate R8 cluster identity/Policy inputs and render W1/W3 handoffs.

Phase A may have null Coder UUIDs and renders a blocked plan. Phase B requires
two verified v4 UUIDs and then emits W1 (Home) and W3 (namespace/admission)
inputs plus a Policy seed plan. No cluster or real account is touched.
"""
import argparse
import json
import re
import sys
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import yaml

EXAMPLE_UUIDS = {
    "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222",
    "33333333-3333-4333-8333-333333333333", "44444444-4444-4444-8444-444444444444",
    "55555555-5555-4555-8555-555555555555", "66666666-6666-4666-8666-666666666666",
    "77777777-7777-4777-8777-777777777777",
}
SECRET_REF = re.compile(r"^[a-z0-9-]+/[a-z0-9-]+/[A-Za-z0-9._-]+$")
PLACEHOLDER = re.compile(r"(?i)\b(replace|changeme|example|placeholder|todo|dummy)\b")


class Invalid(Exception):
    pass


def need(cond, msg):
    if not cond:
        raise Invalid(msg)


def uuid_v4(value, path):
    try:
        parsed = uuid.UUID(str(value))
    except ValueError:
        raise Invalid(f"{path}: not a UUID")
    need(parsed.version == 4 and str(parsed) not in EXAMPLE_UUIDS, f"{path}: needs a verified v4 UUID, not an example")


def secret_ref(value, path):
    need(isinstance(value, dict) and set(value) == {"namespace", "secret", "key"}, f"{path}: Secret reference required")
    ref = f"{value['namespace']}/{value['secret']}/{value['key']}"
    need(SECRET_REF.match(ref) is not None, f"{path}: invalid Secret reference")
    need(not any(t in value["secret"].lower() for t in ("test", "demo", "fake", "synthetic")),
         f"{path}: test-looking Secret name")


def upgrade_platform(cfg):
    """Adapt the existing LabPlatformCandidate into the single cluster contract."""
    if cfg.get("kind") == "LabClusterCandidate":
        return cfg
    need(cfg.get("kind") == "LabPlatformCandidate", "unsupported candidate kind")
    cluster = cfg.get("cluster")
    need(isinstance(cluster, dict), "platform candidate must carry a cluster block")
    coder = cfg["coder"]
    policy = cfg["policy"]
    merged = {
        "kind": "LabClusterCandidate",
        "api_version": "lab.internal/cluster-candidate/v1",
        "environment": cfg.get("environment"),
        "production_ready": cfg.get("production_ready"),
        "idp": cluster["idp"],
        "coder": {
            "access_url": coder["access_url"],
            "app_hostname": coder["app_hostname"],
            "internal_url": coder["internal_url"],
            "namespace": coder["namespace"], "service": coder["service"], "port": coder["port"],
            "roles": {"member": "member", "owner": "owner", "lab_admin_separate": True},
            "admin_secret": cluster["admin_secret"],
            "read_token_secret": coder["read_token_secret"],
            "read_token_scopes": ["workspace:read", "template:read", "user:read"],
        },
        "templates": {tid: {"name": spec["name"], "pool": spec["pool"],
                            "version_id": spec.get("version_id"),
                            "helper": "lab-policy-helper", "admission": "required",
                            "allowed_member_roles": ["member"], "editable_by_members": False}
                      for tid, spec in cfg["templates"].items()},
        "identities": cluster["identities"],
        "policy": {
            "public_listen": policy["public_listen"], "internal_listen": policy["internal_listen"],
            "allowed_origins": coder["allowed_origins"],
            "home": cluster["home"], "gpu": cluster["gpu"],
            "require_home_ready_before_template": True,
            "ledger": cluster["ledger"],
        },
        "registration": cluster["registration"],
        "identity_evidence": cfg["identity_evidence"],
    }
    return merged


def validate(cfg, for_render=False):
    need(cfg.get("kind") == "LabClusterCandidate", "kind must be LabClusterCandidate")
    need(cfg.get("api_version") == "lab.internal/cluster-candidate/v1", "unsupported api_version")
    for value in walk(cfg, "config"):
        if isinstance(value, str) and PLACEHOLDER.search(value) and value not in ("",):
            raise Invalid(f"placeholder value {value!r}")

    identities_ready = all(i.get("coder_user_id") for i in cfg["identities"])
    idp = cfg["idp"]
    issuer = urlsplit(idp["issuer"])
    need(issuer.scheme == "https" and issuer.hostname, "idp.issuer must be https with host")
    need(idp["tls"] is True and idp["persistent"] is True, "identity service must use TLS and a persistent store")
    need("@" not in issuer.netloc, "idp.issuer must not contain userinfo (including empty @)")
    need(idp["reuse_existing_realm"] is False, "a fresh realm is required; existing realms are not reused")
    need(idp["signup_enabled"] is False, "unknown self-signup must stay disabled")
    need(idp["password_min_length"] == 5, "five-character password policy must stay enabled")
    need(idp["default_locale"] == "zh-CN" and "zh-CN" in idp["supported_locales"], "zh-CN locale required")
    redirect = urlsplit(idp["redirect_uri"])
    need(redirect.scheme == "https", "OIDC redirect must be https")
    need(redirect.path == "/api/v2/users/oidc/callback", "redirect path must be the official callback")
    need("@" not in redirect.netloc, "redirect must not contain userinfo")

    coder = cfg["coder"]
    access = urlsplit(coder["access_url"])
    need(access.scheme == "https" and access.hostname, "coder.access_url must be https")
    need(coder["internal_url"].startswith("http://"), "coder.internal_url is cluster HTTP")
    need(coder["namespace"] and coder["service"] and coder["port"] == 3000, "Coder service/port must be 3000")
    need(coder["roles"] == {"member": "member", "owner": "owner", "lab_admin_separate": True},
         "member/owner separation is required")
    need(coder["read_token_scopes"] == ["workspace:read", "template:read", "user:read"],
         "policy read token must use minimal read scopes")
    secret_ref(coder["admin_secret"], "coder.admin_secret")
    secret_ref(coder["read_token_secret"], "coder.read_token_secret")
    def origin(u):
        port = u.port or (443 if u.scheme == "https" else 80)
        return (u.scheme, u.hostname, port)
    need("@" not in access.netloc, "coder.access_url must not contain userinfo")
    need(origin(redirect) == origin(access), "OIDC callback origin must equal the Coder access origin")
    origins = cfg["policy"]["allowed_origins"] or []
    need(len(origins) == 1 and origin(urlsplit(origins[0])) == origin(access),
         "Policy AllowedOrigins must be exactly the public Coder origin")

    templates = cfg["templates"]
    need(isinstance(templates, dict), "templates must be a mapping")
    for tid, spec in templates.items():
        uuid_v4(tid, f"templates.{tid}")
        need(spec.get("editable_by_members") is False, f"templates.{tid}: members must not edit templates")
        need(spec.get("allowed_member_roles") == ["member"], f"templates.{tid}: member-only ACL required")
        need(spec.get("helper") == "lab-policy-helper", f"templates.{tid}: controlled helper required")
        need(spec.get("admission") == "required", f"templates.{tid}: admission required")
        need(spec.get("pool") in ("cpu", "gpu-standard", "gpu-premium"), f"templates.{tid}: unknown pool")
        if spec.get("version_id"):
            uuid_v4(spec["version_id"], f"templates.{tid}.version_id")
        else:
            need(not identities_ready or not spec.get("publish", True),
                 f"templates.{tid}.version_id missing while publish is requested")

    identities = cfg["identities"]
    need(len(identities) == 2, "exactly two synthetic identities are required")
    need({i["alias"] for i in identities} == {"member", "admin"}, "aliases must be member/admin")
    need([i["lab_admin"] for i in identities if i["alias"] == "admin"] == [True], "admin alias must be Lab admin")
    need([i["lab_admin"] for i in identities if i["alias"] == "member"] == [False], "member alias must not be Lab admin")
    seen = set()
    for ident in identities:
        need(re.fullmatch(r"[a-z][a-z0-9-]{2,63}", ident["username"]) is not None,
             "username must be a safe normalized identifier")
        need(re.fullmatch(r"[a-z0-9][a-z0-9.-]*@[a-z0-9.-]+", ident["email"]) is not None,
             "email must be a safe normalized address")
        need(ident["email"].endswith("@users.coder.invalid"), "identities must use the reserved domain")
        for field in ("coder_user_id",):
            if ident[field]:
                uuid_v4(ident[field], f"identities.{ident['alias']}.coder_user_id")
                need(ident[field] not in seen, "duplicate Coder UUID")
                seen.add(ident[field])
        need(ident.get("tier") in ("basic", "gpu", "advanced"), "tier is required")
        q = ident.get("quotas") or {}
        need(q.get("cpu_millicores", 0) > 0 and q.get("memory_bytes", 0) > 0, "positive quota required")
        need(q.get("workspaces", 0) >= 1, "workspace quota required")

    policy = cfg["policy"]
    need(policy["public_listen"].endswith(":8099") and policy["internal_listen"].endswith(":8100"),
         "Policy listeners must be 8099/8100")
    need(policy["home"]["quota_enforced"] is True, "Home quota must be enforced")
    need(policy["gpu"]["standard_pool_open"] is False and policy["gpu"]["premium_pool_open"] is False,
         "GPU pools stay closed until approved")
    need(policy["require_home_ready_before_template"] is True, "do not publish templates before Home ready")
    need(policy["ledger"] == {"sum_all_workspaces": True, "gpu_is_whole_card": True,
                              "utilization_is_not_free": True, "stop_release_via_observation": True},
         "ledger semantics must match R4")
    activation = cfg.get("activation") or {}
    if activation:
        for key in ("home_ready", "admission_ready", "namespace_ready"):
            need(isinstance(activation.get(key), bool), f"activation.{key} must be boolean")
        if any(activation.get(k) for k in ("home_ready", "admission_ready", "namespace_ready")):
            need(activation.get("evidence_ref"), "activation evidence_ref is required when claiming readiness")
            need(activation.get("observed_at"), "activation observed_at is required when claiming readiness")
    reg = cfg["registration"]
    need(reg == {"require_owner_match": True, "require_template_whitelist": True,
                 "require_version_pin": True, "require_build_observed": True,
                 "namespace_source": "policy", "user_labels_trusted": False,
                 "helper": "lab-policy-helper"},
         "registration must come from trusted Policy/template/helper only")
    evidence = cfg["identity_evidence"]
    if identities_ready:
        need(evidence.get("verified") is True, "identity_evidence.verified is required for phase B")
        need(evidence.get("verification_ref"), "identity_evidence.verification_ref is required")
    return "ok"


def walk(obj, path):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk(v, f"{path}[{i}]")
    else:
        yield obj


def sql_str(value):
    return "'" + str(value).replace("'", "''") + "'"


def render(cfg, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    stale = out / "activation_budget.sql"
    if stale.exists():
        stale.unlink()
    identities_ready = all(i.get("coder_user_id") for i in cfg["identities"])
    templates = cfg["templates"]
    templates_ready = bool(templates) and all(
        spec.get("publish") is True and spec.get("version_id") for spec in templates.values())
    activation = cfg.get("activation") or {}
    activation_ready = bool(identities_ready and templates_ready and
                            activation.get("home_ready") is True and
                            activation.get("admission_ready") is True and
                            activation.get("namespace_ready") is True and
                            activation.get("evidence_ref"))
    stage_state = "infrastructure_ready" if identities_ready else "blocked_waiting_identities"
    w1 = {"schema_version": "lab.cluster-w1-input.v1",
          "state": stage_state,
          "stages": {"identities_known": identities_ready, "home_inputs_ready": identities_ready,
                     "template_published": templates_ready, "activation_ready": activation_ready,
                     "member_start_enabled": activation_ready},
          "identities": [{"alias": i["alias"], "coder_user_id": i["coder_user_id"],
                          "home_capacity_bytes": cfg["policy"]["home"]["capacity_bytes"],
                          "quota_enforced": True, "volume_name": None} for i in cfg["identities"]],
          "note": "volume/project/UID are assigned by W1; this file never asserts Home READY"}
    w3 = {"schema_version": "lab.cluster-w3-input.v1",
          "state": stage_state,
          "stages": {"identities_known": identities_ready, "namespace_inputs_ready": identities_ready,
                     "template_published": templates_ready, "activation_ready": activation_ready,
                     "member_start_enabled": activation_ready},
          "public_origin": cfg["coder"]["access_url"],
          "idp": {"issuer": cfg["idp"]["issuer"], "redirect_uri": cfg["idp"]["redirect_uri"],
                  "signup_enabled": False, "password_min_length": 5, "default_locale": "zh-CN",
                  "post_logout_redirect_uri": cfg["coder"]["access_url"] + "/lab/signed-out"},
          "namespace_selector": {"owner_ids": [i["coder_user_id"] for i in cfg["identities"]],
                                 "source": "policy", "include_infra": False},
          "templates": {tid: {"pool": s["pool"], "version_id": s.get("version_id"),
                              "published": s.get("publish") is True,
                              "allowed_roles": s["allowed_member_roles"]}
                        for tid, s in templates.items()},
          "policy": {"public": "lab-policy-public:8099", "internal": "lab-policy-internal:8100"}}
    (out / "w1_inputs.json").write_text(json.dumps(w1, indent=2) + "\n")
    (out / "w3_inputs.json").write_text(json.dumps(w3, indent=2) + "\n")
    lines = ["-- Initial seed: all compute budgets are zero until activation.",
             "BEGIN;"]
    activation_lines = ["-- Activation only after verified Home/admission/namespace readiness.", "BEGIN;"]
    for i in cfg["identities"]:
        uid = i["coder_user_id"]
        if not uid:
            continue
        q = i["quotas"]
        lines.append(f"INSERT INTO subjects (coder_user_id, username, tier, is_admin, status) VALUES "
                     f"({sql_str(uid)}, {sql_str(i['username'])}, {sql_str(i['tier'])}, false, 'active') ON CONFLICT DO NOTHING;")
        lines.append(f"INSERT INTO budgets (coder_user_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, "
                     f"max_workspaces, scratch_bytes, home_bytes) VALUES "
                     f"({sql_str(uid)}, 0, 0, 0, 0, 0, 0, 0) ON CONFLICT DO NOTHING;")
        if i["lab_admin"]:
            lines.append(f"INSERT INTO platform_admins (coder_user_id, source) VALUES ({sql_str(uid)}, 'bootstrap') "
                         f"ON CONFLICT DO NOTHING;")
        activation_lines.append(f"UPDATE budgets SET cpu_millicores={q['cpu_millicores']}, "
                                f"memory_bytes={q['memory_bytes']}, max_workspaces={q['workspaces']}, "
                                f"home_bytes={cfg['policy']['home']['capacity_bytes']} "
                                f"WHERE coder_user_id={sql_str(uid)};")
    lines.append("COMMIT;")
    activation_lines.append("COMMIT;")
    (out / "seed.sql").write_text("\n".join(lines) + "\n")
    activation_plan = {"schema_version": "lab.cluster-activation-plan.v1",
                       "state": "activation_ready" if activation_ready else "activation_pending",
                       "requirements": {"home_ready": activation.get("home_ready") is True,
                                        "admission_ready": activation.get("admission_ready") is True,
                                        "namespace_ready": activation.get("namespace_ready") is True,
                                        "templates_published": templates_ready},
                       "evidence_ref": activation.get("evidence_ref"),
                       "note": "Run activation_budget.sql only when every requirement is verified."}
    (out / "activation_plan.json").write_text(json.dumps(activation_plan, indent=2) + "\n")
    files = ["w1_inputs.json", "w3_inputs.json", "seed.sql", "activation_plan.json"]
    if activation_ready:
        (out / "activation_budget.sql").write_text("\n".join(activation_lines) + "\n")
        files.append("activation_budget.sql")
    grant_plan = {"schema_version": "lab.cluster-grant-plan.v1",
                  "state": "activation_ready" if activation_ready else "approval_required",
                  "grants": [],
                  "note": "Create grants only after a real access request is approved; each grant is pool-scoped and whole-GPU; no automatic insert."}
    (out / "grant_plan.json").write_text(json.dumps(grant_plan, indent=2) + "\n")
    files.append("grant_plan.json")
    return files, identities_ready, templates_ready, activation_ready


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config", type=Path)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--render", metavar="DIR")
    ap.add_argument("--from-platform", action="store_true")
    args = ap.parse_args()
    try:
        cfg = yaml.safe_load(args.config.read_text())
        if args.from_platform:
            cfg = upgrade_platform(cfg)
        if args.render and Path(args.render).exists():
            for name in ["w1_inputs.json", "w3_inputs.json", "seed.sql",
                         "activation_plan.json", "activation_budget.sql", "grant_plan.json"]:
                try:
                    (Path(args.render) / name).unlink()
                except FileNotFoundError:
                    pass
        validate(cfg, for_render=bool(args.render))
        if args.render:
            files, identities_ready, templates_ready, activation_ready = render(cfg, args.render)
            print(json.dumps({"rendered": files,
                              "state": "infrastructure_ready" if identities_ready else "blocked_waiting_identities",
                              "template_state": "published" if templates_ready else "blocked_no_template",
                              "member_start_enabled": activation_ready}))
            return 0 if identities_ready else 2
        print("cluster candidate inputs: ok")
        return 0
    except Invalid as exc:
        print("cluster candidate rejected: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

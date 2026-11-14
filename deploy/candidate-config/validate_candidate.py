#!/usr/bin/env python3
"""Validate and render the Lab platform candidate configuration.

The entry refuses to render a candidate while any value is a placeholder, a
fake UUID, a literal credential or an inconsistent public origin. It never
contacts a cluster and never applies anything.

Usage:
  python3 validate_candidate.py --check candidate.yaml
  python3 validate_candidate.py --render candidate.yaml --out rendered/
"""
import argparse
import json
import re
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse

import yaml

PLACEHOLDER = re.compile(r"(?i)\b(replace|replace_me|changeme|example|placeholder|todo|xxx|dummy)\b")
PLACEHOLDER_UUID = re.compile(r"^0{8}-0{4}-0{4}-0{4}-0{12}$")
# Development/test credentials must never reach a candidate manifest.
FAKE_TOKENS = ("test", "demo", "fake", "synthetic", "read-token")
SECRET_REF = re.compile(r"^([a-z0-9-]+)/([a-z0-9-]+)/([a-zA-Z0-9._-]+)$")
HOSTNAME = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
WILDCARD = re.compile(r"^\*\.([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
TEMPLATE_KEY = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
POOLS = {"cpu", "gpu-standard", "gpu-premium"}
TIERS = {"basic", "gpu", "advanced"}


class Invalid(Exception):
    pass


def require(cond, msg):
    if not cond:
        raise Invalid(msg)


def no_placeholder(value, path):
    if isinstance(value, str):
        require(not PLACEHOLDER.search(value), f"{path}: placeholder value {value!r}")
        require(value.strip() != "", f"{path}: empty value")
    elif isinstance(value, dict):
        for k, v in value.items():
            no_placeholder(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            no_placeholder(v, f"{path}[{i}]")


def real_uuid(value, path, allow_nil=False):
    try:
        parsed = uuid.UUID(str(value))
    except ValueError:
        raise Invalid(f"{path}: {value!r} is not a UUID")
    require(parsed.version == 4, f"{path}: {value} is not an RFC4122 v4 UUID")
    require(not PLACEHOLDER_UUID.match(str(parsed)), f"{path}: all-zero UUID is a template placeholder")
    require(allow_nil or parsed.int != 0, f"{path}: nil UUID")
    return str(parsed)


def secret_ref(value, path):
    require(isinstance(value, dict), f"{path}: must be a Secret reference object")
    require(set(value) == {"namespace", "secret", "key"},
            f"{path}: only 'namespace', 'secret' and 'key' are allowed")
    for field in ("namespace", "secret", "key"):
        require(re.match(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", value[field]),
                f"{path}.{field}: not a DNS label or key name")
    require(not any(t in value["secret"].lower() for t in FAKE_TOKENS), f"{path}: test-looking Secret name")
    return f"{value['namespace']}/{value['secret']}/{value['key']}"


def http_url(value, path, *, https_only):
    u = urlparse(value)
    require(u.scheme in ("http", "https"), f"{path}: must be http(s)")
    require(not u.username and not u.password, f"{path}: must not contain userinfo")
    require(bool(u.hostname), f"{path}: missing host")
    require(u.path in ("", "/"), f"{path}: must be an origin without a path")
    require(not u.query and not u.fragment, f"{path}: must not contain query or fragment")
    if https_only:
        require(u.scheme == "https", f"{path}: must be https")
    require(not PLACEHOLDER.search(u.hostname), f"{path}: placeholder host")
    return u


def validate(cfg, for_render=False):
    require(isinstance(cfg, dict), "configuration must be a mapping")
    no_placeholder(cfg, "config")
    require(cfg.get("kind") == "LabPlatformCandidate", "kind must be LabPlatformCandidate")
    require(cfg.get("api_version") == "lab.internal/candidate/v1", "unsupported api_version")

    environment = cfg.get("environment")
    require(environment in ("review", "candidate"), "environment must be review or candidate")
    if for_render:
        require(environment == "candidate" and cfg.get("production_ready") is True,
                "review profile cannot be rendered as a deployable candidate")

    coder = cfg["coder"]
    internal = http_url(coder["internal_url"], "coder.internal_url", https_only=False)
    access = http_url(coder["access_url"], "coder.access_url", https_only=True)
    require(access.port is not None, "coder.access_url: the public port must be explicit")
    app = coder["app_hostname"]
    require(WILDCARD.match(app), "coder.app_hostname must be a wildcard like *.apps.example")
    app_base = app[2:]
    require(app_base != access.hostname, "coder.app_hostname must be a separate hostname level")
    require(not app_base.endswith("." + access.hostname) and not access.hostname.endswith("." + app_base),
            "coder.app_hostname and access host must not be nested")
    origins = coder["allowed_origins"]
    require(isinstance(origins, list) and len(origins) == 1, "coder.allowed_origins must list exactly the public origin")
    require(origins[0] == f"{access.scheme}://{access.hostname}:{access.port}",
            "coder.allowed_origins must equal the public origin exactly (no wildcard)")
    require(re.match(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", coder["namespace"]), "coder.namespace is not a DNS label")
    require(re.match(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", coder["service"]), "coder.service is not a DNS label")
    require(isinstance(coder["port"], int) and 1 <= coder["port"] <= 65535, "coder.port out of range")

    policy = cfg["policy"]
    require(re.match(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", policy["namespace"]), "policy.namespace is not a DNS label")
    for key in ("database_secret", "csrf_secret"):
        secret_ref(policy[key], f"policy.{key}")
    roles = policy["service_tokens"]
    require(set(roles) == {"runtime", "storage", "provisioner"}, "policy.service_tokens must define the three roles")
    for role, ref in roles.items():
        secret_ref(ref, f"policy.service_tokens.{role}")

    resources = cfg["resources"]
    http_url(resources["url"], "resources.url", https_only=False)
    secret_ref(resources["token_secret"], "resources.token_secret")
    require(re.match(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", resources["namespace"]), "resources.namespace is not a DNS label")

    prov = cfg["provisioner"]
    require(re.match(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", prov["namespace"]), "provisioner.namespace is not a DNS label")
    require(re.match(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", prov["service_account"]), "provisioner.service_account is not a DNS label")
    secret_ref(prov["token_secret"], "provisioner.token_secret")
    require(prov["namespace"] != policy["namespace"],
            "provisioner.namespace must differ from policy.namespace")
    require(prov["namespace"] == coder["namespace"],
            "the helper must read the provisioner token from the Coder namespace")

    pools = cfg["pools"]
    require(set(pools) == POOLS, "pools must define cpu, gpu-standard and gpu-premium")
    for name, pool in pools.items():
        require(isinstance(pool["open"], bool), f"pools.{name}.open must be boolean")
        require(isinstance(pool["max_lease_seconds"], int) and pool["max_lease_seconds"] > 0,
                f"pools.{name}.max_lease_seconds must be positive")
        for tier in pool.get("requires_approval_for", []):
            require(tier in TIERS, f"pools.{name}: unknown tier {tier}")
    require(pools["gpu-premium"]["open"] is False,
            "pools.gpu-premium.open must stay false until premium hardware exists")

    templates = cfg["templates"]
    require(isinstance(templates, dict) and templates, "templates must map at least one reviewed template")
    for tid, spec in templates.items():
        real_uuid(tid, f"templates.{tid}")
        require(TEMPLATE_KEY.match(spec["name"]), f"templates.{tid}.name is not a stable key")
        require(spec["pool"] in POOLS, f"templates.{tid}.pool is unknown")
        require(spec["param_contract"] == "lab.cpu.memory.gpu.scratch.v1",
                f"templates.{tid}: unsupported parameter contract")

    admin = cfg["bootstrap_admin"]
    real_uuid(admin["coder_user_id"], "bootstrap_admin.coder_user_id")
    require(admin.get("source") == "config", "bootstrap_admin.source must be config")

    # No literal credential values: every credential must be a Secret reference
    # validated above, and no long opaque blob may hide in the file.
    opaque = re.compile(r"^[A-Za-z0-9+/=_-]{32,}$")
    uuid_like = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
    for path, value in walk_values(cfg, "config"):
        if (isinstance(value, str) and opaque.match(value) and not uuid_like.match(value)
                and not value.startswith(("http://", "https://", "secret://"))):
            raise Invalid(f"{path}: looks like a literal credential; use a Secret reference")
    return "ok"


def walk_values(obj, path):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk_values(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_values(v, f"{path}[{i}]")
    else:
        yield path, obj


def ref(value):
    return "secret://" + value["namespace"] + "/" + value["secret"] + "/" + value["key"]


def render(cfg, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    env = {
        "LAB_POLICY_DATABASE_URL": ref(cfg["policy"]["database_secret"]),
        "LAB_POLICY_CSRF_KEY": ref(cfg["policy"]["csrf_secret"]),
        "LAB_POLICY_CODER_URL": cfg["coder"]["internal_url"],
        "LAB_POLICY_CODER_ACCESS_URL": cfg["coder"]["access_url"],
        "LAB_POLICY_CODER_APP_HOSTNAME": cfg["coder"]["app_hostname"],
        "LAB_POLICY_ALLOWED_ORIGINS": cfg["coder"]["allowed_origins"][0],
        "LAB_POLICY_RESOURCES_URL": cfg["resources"]["url"],
        "LAB_POLICY_RESOURCES_TOKEN": ref(cfg["resources"]["token_secret"]),
        "LAB_POLICY_SERVICE_TOKENS": ",".join(
            f"{role}:{ref(cfg['policy']['service_tokens'][role])}" for role in ("runtime", "storage", "provisioner")),
    }
    (out / "policy.env").write_text("\n".join(f"{k}={v}" for k, v in sorted(env.items())) + "\n")
    summary = {
        "environment": cfg["environment"],
        "coder": {"namespace": cfg["coder"]["namespace"], "access_url": cfg["coder"]["access_url"],
                  "app_hostname": cfg["coder"]["app_hostname"]},
        "policy": {"namespace": cfg["policy"]["namespace"]},
        "resources": {"namespace": cfg["resources"]["namespace"], "url": cfg["resources"]["url"]},
        "provisioner": {"namespace": cfg["provisioner"]["namespace"],
                        "service_account": cfg["provisioner"]["service_account"]},
        "pools": cfg["pools"],
        "templates": cfg["templates"],
        "bootstrap_admin": cfg["bootstrap_admin"]["coder_user_id"],
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    lines = ["-- Review-only seed plan. Run only against a fresh candidate database.",
             "BEGIN;"]
    for name, pool in sorted(cfg["pools"].items()):
        approvals = ",".join(sorted(pool.get("requires_approval_for", [])))
        lines.append(
            "INSERT INTO resource_pools (id, display_name, open, closed_reason, gpu_model, max_lease_seconds, requires_approval_for) "
            f"VALUES ('{name}', '{pool['display_name']}', {str(pool['open']).lower()}, "
            f"'{pool.get('closed_reason', '')}', '{pool.get('gpu_model', 'none')}', {pool['max_lease_seconds']}, "
            f"'{{{approvals}}}') ON CONFLICT (id) DO UPDATE SET open=EXCLUDED.open;")
    for tid, spec in sorted(cfg["templates"].items()):
        lines.append(f"INSERT INTO pool_templates (template_id, pool_id) VALUES ('{tid}', '{spec['pool']}') "
                     "ON CONFLICT (template_id) DO UPDATE SET pool_id=EXCLUDED.pool_id;")
    lines.append("COMMIT;")
    (out / "seed.sql").write_text("\n".join(lines) + "\n")
    return ["policy.env", "summary.json", "seed.sql"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config", type=Path)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--render", metavar="DIR")
    args = ap.parse_args()
    try:
        cfg = yaml.safe_load(args.config.read_text())
        validate(cfg, for_render=bool(args.render))
        if args.render:
            files = render(cfg, args.render)
            print("rendered: " + ", ".join(files))
        else:
            print("candidate configuration: ok")
        return 0
    except Invalid as e:
        print(f"candidate configuration rejected: {e}", file=sys.stderr)
        return 1
    except (KeyError, TypeError) as e:
        print(f"candidate configuration rejected: missing or mistyped field {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

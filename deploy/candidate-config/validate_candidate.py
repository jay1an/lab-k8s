#!/usr/bin/env python3
"""Validate and render the Lab platform candidate configuration.

Validation is strict: placeholders, synthetic example identifiers, literal
credentials, inconsistent origins and unresolved image digests are refused.
Rendering never executes anything and never prints a Secret value.

  python3 validate_candidate.py --check candidate.yaml
  python3 validate_candidate.py candidate.yaml --render rendered/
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
# Identifiers used by the shared example must never be accepted as real.
EXAMPLE_UUIDS = {
    "11111111-1111-4111-8111-111111111111",
    "22222222-2222-4222-8222-222222222222",
    "33333333-3333-4333-8333-333333333333",
    "44444444-4444-4444-8444-444444444444",
    "55555555-5555-4555-8555-555555555555",
    "66666666-6666-4666-8666-666666666666",
    "77777777-7777-4777-8777-777777777777",
}
FAKE_TOKENS = ("test", "demo", "fake", "synthetic", "read-token")
SECRET_REF = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?/[a-z0-9]([-a-z0-9]*[a-z0-9])?/[A-Za-z0-9._-]+$")
DNS_LABEL = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")
WILDCARD = re.compile(r"^\*\.([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
TEMPLATE_KEY = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
DIGEST = re.compile(r"^sha256:[a-f0-9]{64}$")
POOLS = {"cpu", "gpu-standard", "gpu-premium"}
TIERS = {"basic", "gpu", "advanced"}


class Invalid(Exception):
    pass


class Blocked(Exception):
    """Configuration is syntactically valid but not deployable yet."""


def require(cond, msg):
    if not cond:
        raise Invalid(msg)


def no_placeholder(value, path):
    if isinstance(value, str):
        require(not PLACEHOLDER.search(value), f"{path}: placeholder value {value!r}")
    elif isinstance(value, dict):
        for k, v in value.items():
            no_placeholder(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            no_placeholder(v, f"{path}[{i}]")


def real_uuid(value, path):
    try:
        parsed = uuid.UUID(str(value))
    except ValueError:
        raise Invalid(f"{path}: {value!r} is not a UUID")
    require(parsed.version == 4, f"{path}: {value} is not an RFC4122 v4 UUID")
    require(str(parsed) not in EXAMPLE_UUIDS, f"{path}: {value} is a shared-example identifier")


def verified_uuid(value, path, allowlist):
    real_uuid(value, path)
    require(str(value) in allowlist, f"{path}: {value} is not in identity_evidence.verified_user_ids")
    return str(value)


def secret_ref(value, path, policy_namespace):
    require(isinstance(value, dict), f"{path}: must be a Secret reference object")
    require(set(value) == {"namespace", "secret", "key"},
            f"{path}: only 'namespace', 'secret' and 'key' are allowed")
    for field in ("namespace", "secret", "key"):
        require(DNS_LABEL.match(value[field]) or field == "key",
                f"{path}.{field}: not a DNS label or key name")
    require(not any(t in value["secret"].lower() for t in FAKE_TOKENS), f"{path}: test-looking Secret name")
    require(value["namespace"] == policy_namespace,
            f"{path}: Kubernetes cannot reference a Secret across namespaces; "
            f"create it in {policy_namespace!r}")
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
    return u


def origin_of(u, hostname=None):
    """Browser origin with the default https port normalized away."""
    host = hostname or u.hostname
    if u.port in (None, 443) and u.scheme == "https":
        return f"https://{host}"
    return f"{u.scheme}://{host}:{u.port}"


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
    require(internal.hostname == f"{coder['service']}.{coder['namespace']}.svc.cluster.local",
            "coder.internal_url must be <service>.<namespace>.svc.cluster.local")
    require(internal.port == coder["port"],
            "coder.internal_url port must equal coder.port")
    access = http_url(coder["access_url"], "coder.access_url", https_only=True)
    app = coder["app_hostname"]
    require(WILDCARD.match(app), "coder.app_hostname must be a wildcard like *.apps.example")
    app_base = app[2:]
    require("." in app_base, "coder.app_hostname needs a registrable domain")
    origins = coder["allowed_origins"]
    require(isinstance(origins, list) and len(origins) == 1, "coder.allowed_origins must list exactly the public origin")
    require(origin_of(urlparse(origins[0])) == origin_of(access),
            "coder.allowed_origins must equal the public origin (default https port may be omitted)")
    for key in ("namespace", "service"):
        require(DNS_LABEL.match(coder[key]), f"coder.{key} is not a DNS label")
    require(isinstance(coder["port"], int) and 1 <= coder["port"] <= 65535, "coder.port out of range")

    policy = cfg["policy"]
    require(DNS_LABEL.match(policy["namespace"]), "policy.namespace is not a DNS label")
    require(policy["public_listen"].endswith(":8099"), "policy.public_listen must end with :8099")
    require(policy["internal_listen"].endswith(":8100"), "policy.internal_listen must end with :8100")
    secret_ref(policy["database_secret"], "policy.database_secret", policy["namespace"])
    secret_ref(policy["csrf_secret"], "policy.csrf_secret", policy["namespace"])
    roles = policy["service_tokens"]
    require(set(roles) == {"runtime", "storage", "provisioner"}, "policy.service_tokens must define the three roles")
    for role in ("runtime", "storage", "provisioner"):
        secret_ref(roles[role], f"policy.service_tokens.{role}", policy["namespace"])
    secret_ref(coder["read_token_secret"], "coder.read_token_secret", policy["namespace"])

    resources = cfg["resources"]
    http_url(resources["url"], "resources.url", https_only=False)
    secret_ref(resources["token_secret"], "resources.token_secret", policy["namespace"])

    prov = cfg["provisioner"]
    for key in ("namespace", "service_account"):
        require(DNS_LABEL.match(prov[key]), f"provisioner.{key} is not a DNS label")
    secret_ref(prov["token_secret"], "provisioner.token_secret", policy["namespace"])
    require(prov["namespace"] == coder["namespace"],
            "the helper must read its token from the Coder namespace")
    require(prov["namespace"] != policy["namespace"],
            "provisioner.namespace must differ from policy.namespace")

    pools = cfg["pools"]
    require(set(pools) == POOLS, "pools must define cpu, gpu-standard and gpu-premium")
    for name, pool in pools.items():
        require(isinstance(pool["open"], bool), f"pools.{name}.open must be boolean")
        require(isinstance(pool["max_lease_seconds"], int) and pool["max_lease_seconds"] > 0,
                f"pools.{name}.max_lease_seconds must be positive")
        require(pool.get("display_name"), f"pools.{name}.display_name is required")
        for tier in pool.get("requires_approval_for", []):
            require(tier in TIERS, f"pools.{name}: unknown tier {tier}")
    require(pools["gpu-premium"]["open"] is False,
            "pools.gpu-premium.open must stay false until premium hardware exists")

    evidence = cfg["identity_evidence"]
    require(evidence.get("verified") is True, "identity_evidence.verified must be true")
    require(evidence.get("verification_ref"), "identity_evidence.verification_ref is required")
    users = [str(u) for u in evidence.get("verified_user_ids", [])]
    templates_seen = [str(t) for t in evidence.get("verified_template_ids", [])]
    for u in users:
        real_uuid(u, "identity_evidence.verified_user_ids")
    for t in templates_seen:
        real_uuid(t, "identity_evidence.verified_template_ids")

    templates = cfg["templates"]
    require(isinstance(templates, dict) and templates, "templates must map at least one reviewed template")
    for tid, spec in templates.items():
        real_uuid(tid, f"templates.{tid}")
        require(tid in templates_seen, f"templates.{tid}: not listed in identity_evidence.verified_template_ids")
        require(TEMPLATE_KEY.match(spec["name"]), f"templates.{tid}.name is not a stable key")
        require(spec["pool"] in POOLS, f"templates.{tid}.pool is unknown")
        require(spec["param_contract"] == "lab.cpu.memory.gpu.scratch.v1",
                f"templates.{tid}: unsupported parameter contract")

    admin = cfg["bootstrap_admin"]
    verified_uuid(admin["coder_user_id"], "bootstrap_admin.coder_user_id", set(users))
    require(admin.get("source") == "config", "bootstrap_admin.source must be config")

    opaque = re.compile(r"^[A-Za-z0-9+/=_-]{32,}$")
    uuid_like = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
    for path, value in walk_values(cfg, "config"):
        if (isinstance(value, str) and opaque.match(value) and not uuid_like.match(value)
                and not value.startswith(("http://", "https://"))
                and value not in ("",)):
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


def sql_string(value):
    return "'" + str(value).replace("'", "''") + "'"


def secret_marker(value):
    return "secretKeyRef:" + value["namespace"] + "/" + value["secret"] + "/" + value["key"]


def render(cfg, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    policy = cfg["policy"]
    env = {
        "LAB_POLICY_DATABASE_URL": secret_marker(policy["database_secret"]),
        "LAB_POLICY_CSRF_KEY": secret_marker(policy["csrf_secret"]),
        "LAB_POLICY_CODER_URL": cfg["coder"]["internal_url"],
        "LAB_POLICY_CODER_TOKEN": secret_marker(cfg["coder"]["read_token_secret"]),
        "LAB_POLICY_CODER_ACCESS_URL": cfg["coder"]["access_url"],
        "LAB_POLICY_CODER_APP_HOSTNAME": cfg["coder"]["app_hostname"],
        "LAB_POLICY_ALLOWED_ORIGINS": cfg["coder"]["allowed_origins"][0],
        "LAB_POLICY_CODER_NAMESPACE": cfg["coder"]["namespace"],
        "LAB_POLICY_CODER_SERVICE": cfg["coder"]["service"],
        "LAB_POLICY_CODER_PORT": str(cfg["coder"]["port"]),
        "LAB_POLICY_PROVISIONER_NAMESPACE": cfg["provisioner"]["namespace"],
        "LAB_POLICY_PROVISIONER_SA": cfg["provisioner"]["service_account"],
        "LAB_POLICY_PUBLIC_LISTEN": policy["public_listen"],
        "LAB_POLICY_INTERNAL_LISTEN": policy["internal_listen"],
        "LAB_POLICY_RESOURCES_URL": cfg["resources"]["url"],
        "LAB_POLICY_RESOURCES_TOKEN": secret_marker(cfg["resources"]["token_secret"]),
        "LAB_POLICY_RUNTIME_TOKEN": secret_marker(policy["service_tokens"]["runtime"]),
        "LAB_POLICY_STORAGE_TOKEN": secret_marker(policy["service_tokens"]["storage"]),
        "LAB_POLICY_PROVISIONER_TOKEN": secret_marker(policy["service_tokens"]["provisioner"]),
        "LAB_POLICY_BOOTSTRAP_ADMIN": cfg["bootstrap_admin"]["coder_user_id"],
    }
    (out / "policy.env").write_text("\n".join(f"{k}={v}" for k, v in sorted(env.items())) + "\n")

    blockers = []
    images = cfg.get("images", {})
    for name in ("policy", "resources", "coder"):
        digest = (images.get(name) or {}).get("digest")
        if not digest:
            blockers.append(f"images.{name}.digest missing")
        elif not DIGEST.match(digest):
            raise Invalid(f"images.{name}.digest is not a sha256 digest")
    summary = {
        "environment": cfg["environment"],
        "deployable": not blockers,
        "blockers": blockers,
        "source_ref": cfg.get("source_ref"),
        "coder": {"namespace": cfg["coder"]["namespace"], "service": cfg["coder"]["service"],
                  "port": cfg["coder"]["port"], "access_url": cfg["coder"]["access_url"],
                  "app_hostname": cfg["coder"]["app_hostname"]},
        "policy": {"namespace": policy["namespace"], "public_listen": policy["public_listen"],
                   "internal_listen": policy["internal_listen"]},
        "resources": {"namespace": cfg["resources"]["namespace"], "url": cfg["resources"]["url"]},
        "images": images,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")

    if not blockers:
        (out / "deployment.patch.yaml").write_text(deployment_patch(cfg))

    lines = ["-- Review-only seed plan. Run only against a fresh candidate database.", "BEGIN;"]
    for name, pool in sorted(cfg["pools"].items()):
        approvals = ",".join(sorted(pool.get("requires_approval_for", [])))
        lines.append(
            "INSERT INTO resource_pools (id, display_name, open, closed_reason, gpu_model, max_lease_seconds, requires_approval_for) "
            f"VALUES ({sql_string(name)}, {sql_string(pool['display_name'])}, {str(pool['open']).lower()}, "
            f"{sql_string(pool.get('closed_reason', ''))}, {sql_string(pool.get('gpu_model', 'none'))}, "
            f"{pool['max_lease_seconds']}, {sql_string('{' + approvals + '}')}) "
            "ON CONFLICT (id) DO UPDATE SET display_name=EXCLUDED.display_name, open=EXCLUDED.open;")
    for tid, spec in sorted(cfg["templates"].items()):
        lines.append(f"INSERT INTO pool_templates (template_id, pool_id) VALUES ({sql_string(tid)}, {sql_string(spec['pool'])}) "
                     "ON CONFLICT (template_id) DO UPDATE SET pool_id=EXCLUDED.pool_id;")
    admin = cfg["bootstrap_admin"]["coder_user_id"]
    lines.append("INSERT INTO subjects (coder_user_id, username, tier, is_admin, status) "
                 f"VALUES ({sql_string(admin)}, 'bootstrap-admin', 'basic', false, 'active') ON CONFLICT DO NOTHING;")
    lines.append("INSERT INTO platform_admins (coder_user_id, source) "
                 f"VALUES ({sql_string(admin)}, 'bootstrap') ON CONFLICT DO NOTHING;")
    lines.append("COMMIT;")
    (out / "seed.sql").write_text("\n".join(lines) + "\n")
    return ["policy.env", "summary.json", "seed.sql"] + ([] if blockers else ["deployment.patch.yaml"])


def deployment_patch(cfg):
    """A review-only env patch using native secretKeyRef, never literal values."""
    policy = cfg["policy"]

    def ref(value):
        return "secretKeyRef:" + value["namespace"] + "/" + value["secret"] + "/" + value["key"]

    env = [
        ("LAB_POLICY_DATABASE_URL", ref(policy["database_secret"])),
        ("LAB_POLICY_CSRF_KEY", ref(policy["csrf_secret"])),
        ("LAB_POLICY_CODER_URL", cfg["coder"]["internal_url"]),
        ("LAB_POLICY_CODER_TOKEN", ref(cfg["coder"]["read_token_secret"])),
        ("LAB_POLICY_CODER_ACCESS_URL", cfg["coder"]["access_url"]),
        ("LAB_POLICY_CODER_APP_HOSTNAME", cfg["coder"]["app_hostname"]),
        ("LAB_POLICY_ALLOWED_ORIGINS", cfg["coder"]["allowed_origins"][0]),
        ("LAB_POLICY_RESOURCES_URL", cfg["resources"]["url"]),
        ("LAB_POLICY_RESOURCES_TOKEN", ref(cfg["resources"]["token_secret"])),
        ("LAB_POLICY_RUNTIME_TOKEN", ref(policy["service_tokens"]["runtime"])),
        ("LAB_POLICY_STORAGE_TOKEN", ref(policy["service_tokens"]["storage"])),
        ("LAB_POLICY_PROVISIONER_TOKEN", ref(policy["service_tokens"]["provisioner"])),
        ("LAB_POLICY_BOOTSTRAP_ADMIN", cfg["bootstrap_admin"]["coder_user_id"]),
    ]
    lines = [
        "# Review only: convert each secretKeyRef into a native env entry before applying.",
        "spec:",
        "  template:",
        "    spec:",
        "      containers:",
        "        - name: lab-policy",
        "          env:",
    ]
    for key, value in env:
        if value.startswith("secretKeyRef:"):
            _, namespace, secret, key_name = value.split(":", 1)[0], None, None, None
            parts = value.split("/", 1) if False else None
        # parse "secretKeyRef:ns/name/key"
    for key, value in env:
        if value.startswith("secretKeyRef:"):
            _, path = value.split(":", 1)
            namespace, secret, key_name = path.split("/")
            lines.append(f"            - name: {key}")
            lines.append("              valueFrom:")
            lines.append("                secretKeyRef:")
            lines.append(f"                  name: {secret}")
            lines.append(f"                  key: {key_name}")
        else:
            lines.append(f"            - name: {key}")
            lines.append(f"              value: {json.dumps(value)}")
    lines.append("# All Secrets above must exist in the Policy namespace; cross-namespace")
    lines.append("# secretKeyRef is not valid, so the Coder read token is copied into it.")
    return "\n".join(lines) + "\n"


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

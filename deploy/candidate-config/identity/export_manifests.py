#!/usr/bin/env python3
"""Export W2 candidate manifests and the public identity runtime config.

The trusted issuer must come from explicit candidate input; the downloaded JSON
does not establish its own trust. Values are non-secret; no token/password.
"""
import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[3]
FILES = {
    "policy.yaml": ROOT / "services/lab-policy/deploy/lab-policy.yaml",
    "idp.yaml": ROOT / "deploy/candidate-config/identity/keycloak.yaml",
    "idp-init.yaml": ROOT / "deploy/candidate-config/identity/realm-client.yaml",
    "coder-oidc-only.patch.yaml": ROOT / "deploy/candidate-config/identity/coder-oidc-only.patch.yaml",
    "SECRETS.md": ROOT / "deploy/candidate-config/SECRETS.md",
}
SCHEMA = "lab.identity-runtime.v1"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_url(raw, path):
    if not isinstance(raw, str) or not raw:
        raise SystemExit(f"{path}: URL is required")
    u = urlsplit(raw)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise SystemExit(f"{path}: invalid URL")
    if "@" in u.netloc or u.username is not None or u.password is not None:
        raise SystemExit(f"{path}: userinfo is not allowed")
    if u.query or u.fragment:
        raise SystemExit(f"{path}: query/fragment is not allowed")
    return u


def normalize(u):
    port = u.port or (443 if u.scheme == "https" else 80)
    return (u.scheme, u.hostname.lower(), port, u.path.rstrip("/"))


def identity_config(cfg):
    issuer_raw = cfg["idp"]["issuer"]
    trusted_raw = cfg["idp"].get("trusted_issuer")
    if not trusted_raw:
        raise SystemExit("idp.trusted_issuer is required; the JSON cannot prove itself")
    issuer = parse_url(issuer_raw, "idp.issuer")
    trusted = parse_url(trusted_raw, "idp.trusted_issuer")
    if normalize(issuer) != normalize(trusted):
        raise SystemExit("idp.issuer and trusted_issuer must be the same explicit origin/path")
    if not re.fullmatch(r"/realms/[A-Za-z0-9._-]+", issuer.path.rstrip("/")):
        raise SystemExit("idp.issuer path must be /realms/<realm>")
    access = parse_url(cfg["coder"]["access_url"], "coder.access_url")
    if access.scheme != "https":
        raise SystemExit("coder.access_url must be https for the candidate")
    post = access.scheme + "://" + access.netloc + "/lab/signed-out"
    end = issuer_raw.rstrip("/") + "/protocol/openid-connect/logout"
    config = {
        "schema_version": SCHEMA,
        "issuer": issuer_raw.rstrip("/"),
        "client_id": cfg["idp"]["client_id"],
        "end_session_endpoint": end,
        "post_logout_redirect_uri": post,
    }
    # Mirror of the current frontend validator (defence in depth; W4 runs the real one).
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", config["client_id"]):
        raise SystemExit("client_id is invalid")
    if parse_url(end, "end_session_endpoint").path != issuer.path.rstrip("/") + "/protocol/openid-connect/logout":
        raise SystemExit("end_session_endpoint is not on the issuer")
    if parse_url(post, "post_logout_redirect_uri").path != "/lab/signed-out":
        raise SystemExit("post_logout_redirect_uri must be /lab/signed-out")
    return config, access


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config", type=Path)
    ap.add_argument("--outdir", type=Path, required=True)
    ap.add_argument("--source-root", type=Path, default=None)
    args = ap.parse_args()
    global ROOT
    if args.source_root is not None:
        ROOT = args.source_root.resolve()
    if not (ROOT / "services" / "lab-policy").exists():
        sys.exit("source root is not the candidate checkout: " + str(ROOT))
    cfg = yaml.safe_load(args.config.read_text())
    config, access = identity_config(cfg)
    out = args.outdir
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    mapping = {}
    blockers = []
    for name, source in FILES.items():
        target = out / name
        target.write_bytes(source.read_bytes())
        mapping[name] = {"source": str(source), "sha256": sha(source)}
        if "REPLACE" in source.read_text() and name in ("policy.yaml", "idp.yaml"):
            blockers.append(f"{name}: image digest placeholder")
    payload = json.dumps(config, indent=2) + "\n"
    for name in ("identity-config.json", "logout-config.json"):
        (out / name).write_text(payload)
        os.chmod(out / name, 0o600)
        mapping[name] = {"source": "generated from explicit candidate input",
                         "sha256": hashlib.sha256((out / name).read_bytes()).hexdigest()}
    origin = config["post_logout_redirect_uri"].rsplit("/lab/signed-out", 1)[0]
    build_env = "\n".join([
        "VITE_IDP_STATIC_CONFIG=true",
        "VITE_IDP_ISSUER=" + config["issuer"],
        "VITE_IDP_CLIENT_ID=" + config["client_id"],
        "VITE_IDP_END_SESSION_ENDPOINT=" + config["end_session_endpoint"],
        "VITE_IDP_POST_LOGOUT_REDIRECT=" + config["post_logout_redirect_uri"],
        "VITE_IDP_TRUSTED_ISSUER=" + cfg["idp"]["trusted_issuer"].rstrip("/"),
    ]) + "\n"
    (out / "identity-build.env").write_text(build_env)
    os.chmod(out / "identity-build.env", 0o600)
    mapping["identity-build.env"] = {"source": "generated from explicit trusted_issuer",
                                     "sha256": hashlib.sha256((out / "identity-build.env").read_bytes()).hexdigest()}
    import subprocess
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
    manifest = {"schema_version": "lab.w2-export.v1",
                "source_root": str(ROOT), "source_commit": commit, "source_dirty": dirty,
                "outdir": str(out), "files": mapping, "blockers": blockers,
                "deployable": not blockers,
                "public_origin": origin,
                "trusted_issuer_source": "idp.trusted_issuer in candidate input",
                "secrets": "see SECRETS.md; all values are operator-supplied"}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    os.chmod(out / "manifest.json", 0o600)
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

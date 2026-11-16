#!/usr/bin/env python3
"""Export W2 candidate manifests into an explicit W3 outdir with hashes.

The bundle may be blocked (image digests/TLS/DB secrets not present); the
manifest lists blockers instead of pretending deployability.
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
FILES = {
    "policy.yaml": ROOT / "services/lab-policy/deploy/lab-policy.yaml",
    "idp.yaml": ROOT / "deploy/candidate-config/identity/keycloak.yaml",
    "idp-init.yaml": ROOT / "deploy/candidate-config/identity/realm-client.yaml",
    "coder-oidc-only.patch.yaml": ROOT / "deploy/candidate-config/identity/coder-oidc-only.patch.yaml",
    "SECRETS.md": ROOT / "deploy/candidate-config/SECRETS.md",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    logout = {"issuer": cfg["idp"]["issuer"], "client_id": cfg["idp"]["client_id"],
              "end_session_endpoint": cfg["idp"]["issuer"].rstrip("/") + "/protocol/openid-connect/logout",
              "post_logout_redirect_uri": cfg["coder"]["access_url"] + "/lab/signed-out"}
    (out / "logout-config.json").write_text(json.dumps(logout, indent=2) + "\n")
    mapping["logout-config.json"] = {"source": "generated", "sha256": hashlib.sha256(
        (out / "logout-config.json").read_bytes()).hexdigest()}
    if not any(k for k in ("policy.yaml", "idp.yaml")):
        blockers.append("missing manifests")
    import subprocess
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
    manifest = {"schema_version": "lab.w2-export.v1",
                "source_root": str(ROOT), "source_commit": commit, "source_dirty": dirty,
                "outdir": str(out), "files": mapping,
                "blockers": blockers, "deployable": not blockers,
                "secrets": "see SECRETS.md; all values are operator-supplied"}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    for name in ("logout-config.json", "manifest.json"):
        os.chmod(out / name, 0o600)
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

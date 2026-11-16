#!/usr/bin/env python3
"""Offline audit of the Lab Policy deployment manifest for R8 candidate wiring."""
import argparse
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "services/lab-policy/deploy/lab-policy.yaml"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, default=MANIFEST)
    args = ap.parse_args()
    docs = [d for d in yaml.safe_load_all(args.manifest.read_text()) if d]
    findings = []
    container = None
    for doc in docs:
        if doc.get("kind") == "Deployment":
            container = doc["spec"]["template"]["spec"]["containers"][0]
    if container is None:
        print(json.dumps({"ok": False, "findings": ["no Deployment container"]}))
        return 1
    env = {e["name"]: e.get("value") for e in container.get("env", [])}
    if "envFrom" in container:
        findings.append("undeclared envFrom is still present")
    image = container.get("image", "")
    if not re.match(r"^.+@sha256:[a-f0-9]{64}$", image):
        findings.append("image is not pinned by a real sha256 digest")
    if env.get("LAB_POLICY_PUBLIC_LISTEN") != "0.0.0.0:8099":
        findings.append("public listener is not 0.0.0.0:8099")
    if env.get("LAB_POLICY_INTERNAL_LISTEN") != "0.0.0.0:8100":
        findings.append("internal listener is not 0.0.0.0:8100")
    if env.get("LAB_POLICY_CODER_PORT") != "3000":
        findings.append("Coder service port is not 3000")
    origins = env.get("LAB_POLICY_ALLOWED_ORIGINS", "")
    if not origins.startswith("https://"):
        findings.append("AllowedOrigins must be the public HTTPS origin")
    if env.get("LAB_POLICY_CODER_ACCESS_URL") and env.get("LAB_POLICY_CODER_ACCESS_URL") != origins:
        findings.append("Coder access URL and AllowedOrigins differ")
    if "LAB_POLICY_DATABASE_URL" in env:
        findings.append("literal database URL must be a Secret reference")
    if env.get("LAB_POLICY_CODER_TOKEN"):
        findings.append("literal Coder token must be a Secret reference")
    print(json.dumps({"ok": not findings, "findings": findings,
                      "env_keys": sorted(env), "image": image,
                      "candidate_values": {"port": env.get("LAB_POLICY_CODER_PORT"),
                                           "allowed_origins": origins}}, indent=2))
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())

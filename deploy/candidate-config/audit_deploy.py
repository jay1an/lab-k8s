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
SECRETS = {
    "LAB_POLICY_DATABASE_URL": ("lab-policy-db", "url"),
    "LAB_POLICY_CSRF_KEY": ("lab-policy-csrf", "key"),
    "LAB_POLICY_CODER_TOKEN": ("lab-policy-coder-read", "token"),
    "LAB_POLICY_RUNTIME_TOKEN": ("lab-policy-tokens", "runtime"),
    "LAB_POLICY_STORAGE_TOKEN": ("lab-policy-tokens", "storage"),
    "LAB_POLICY_PROVISIONER_TOKEN": ("lab-policy-tokens", "provisioner"),
    "LAB_POLICY_RESOURCES_TOKEN": ("lab-resources-read", "token"),
}
VALUES = {
    "LAB_POLICY_CODER_URL": "http://coder.lab-coder-official.svc.cluster.local:3000",
    "LAB_POLICY_PUBLIC_LISTEN": "0.0.0.0:8099",
    "LAB_POLICY_INTERNAL_LISTEN": "0.0.0.0:8100",
    "LAB_POLICY_ALLOWED_ORIGINS": "https://coder-candidate.lab.internal",
    "LAB_POLICY_CODER_ACCESS_URL": "https://coder-candidate.lab.internal",
    "LAB_POLICY_CODER_APP_HOSTNAME": "*.apps.coder-candidate.lab.internal",
    "LAB_POLICY_CODER_PORT": "3000",
    "LAB_POLICY_CODER_NAMESPACE": "lab-coder-official",
    "LAB_POLICY_CODER_SERVICE": "coder",
    "LAB_POLICY_PROVISIONER_NAMESPACE": "lab-coder-official",
    "LAB_POLICY_PROVISIONER_SA": "coder",
    "LAB_POLICY_RESOURCES_URL": "http://lab-resources.lab-resources.svc.cluster.local:18710",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, default=MANIFEST)
    args = ap.parse_args()
    docs = [d for d in yaml.safe_load_all(args.manifest.read_text()) if d]
    deployment = next((d for d in docs if d.get("kind") == "Deployment"), None)
    findings = []
    if deployment is None:
        print(json.dumps({"ok": False, "findings": ["no Deployment"]}))
        return 1
    pod = deployment["spec"]["template"]["spec"]
    container = pod["containers"][0]
    if "envFrom" in container:
        findings.append("undeclared envFrom is still present")
    image = container.get("image", "")
    if not re.match(r"^.+@sha256:[a-f0-9]{64}$", image):
        findings.append("image is not pinned by a real sha256 digest")
    entries = {e["name"]: e for e in container.get("env", [])}
    for name, (secret, key) in SECRETS.items():
        entry = entries.get(name)
        if not entry:
            findings.append(f"missing required input {name}")
            continue
        if "value" in entry:
            findings.append(f"{name} must be a Secret reference, not a literal value")
            continue
        ref = (entry.get("valueFrom") or {}).get("secretKeyRef") or {}
        if ref.get("name") != secret or ref.get("key") != key:
            findings.append(f"{name} references the wrong Secret/key")
    for name, wanted in VALUES.items():
        entry = entries.get(name)
        if not entry:
            findings.append(f"missing required input {name}")
        elif entry.get("value") != wanted:
            findings.append(f"{name} has an unexpected value")
        elif "valueFrom" in entry:
            findings.append(f"{name} must be a literal value, not a Secret")
    if pod.get("serviceAccountName") and pod["serviceAccountName"] != "lab-policy":
        findings.append("service account is not the policy identity")
    print(json.dumps({"ok": not findings, "findings": findings, "image": image,
                      "secret_refs": {k: (v.get("valueFrom") or {}).get("secretKeyRef")
                                      for k, v in entries.items() if "valueFrom" in v},
                      "listeners": {"public": VALUES["LAB_POLICY_PUBLIC_LISTEN"],
                                    "internal": VALUES["LAB_POLICY_INTERNAL_LISTEN"]}}, indent=2))
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())

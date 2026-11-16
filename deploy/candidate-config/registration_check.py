#!/usr/bin/env python3
"""Validate one Coder workspace observation against the trusted R8 whitelist.

The observation must carry evidence that both Coder API and the Policy DB were
queried; caller-asserted labels or a bare verified flag are not accepted.
"""
import argparse
import json
import sys
from pathlib import Path

import yaml


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config", type=Path)
    ap.add_argument("observation", type=Path)
    args = ap.parse_args()
    cfg = yaml.safe_load(args.config.read_text())
    obs = json.loads(args.observation.read_text())
    problems = []
    ids = {i["coder_user_id"]: i for i in cfg["identities"] if i.get("coder_user_id")}
    templates = cfg["templates"]
    name = obs.get("workspace_id")
    owner = obs.get("owner_id")
    tid = obs.get("template_id")
    version = obs.get("template_version_id")
    build = obs.get("build_id")
    status = obs.get("build_status")
    binding = obs.get("binding") or {}
    source = obs.get("source") or {}
    if not name:
        problems.append("outer workspace_id is required")
    if not build:
        problems.append("outer build_id is required")
    if owner not in ids:
        problems.append("owner is not one of the two verified identities")
    if tid not in templates:
        problems.append("template is not on the approved whitelist")
    elif not version or (templates[tid].get("version_id") and templates[tid]["version_id"] != version):
        problems.append("template version is not the pinned/observed version")
    if status not in ("succeeded", "running", "stopped"):
        problems.append("build is not observed as succeeded/running/stopped")
    if binding.get("workspace_id") != name:
        problems.append("binding workspace id mismatch")
    if binding.get("coder_user_id") != owner:
        problems.append("binding owner mismatch")
    if not binding.get("build_id") or binding.get("build_id") != build:
        problems.append("binding build_id is missing or differs from the observed build")
    if binding.get("template_id") != tid or binding.get("template_version_id") != version:
        problems.append("binding template/version mismatch")
    expected_ns = "coder-u-" + str(owner)
    if binding.get("namespace") != expected_ns:
        problems.append("binding namespace must be coder-u-<owner>")
    if obs.get("trusted_user_labels") or obs.get("verified"):
        problems.append("caller-asserted labels/verified flags are not evidence")
    if source.get("coder_api") is not True or source.get("policy_db") is not True or not source.get("captured_at"):
        problems.append("observation must record Coder API and Policy DB query evidence")
    print(json.dumps({"ok": not problems, "problems": problems,
                      "workspace_id": name, "owner": owner, "template": tid,
                      "version": version, "build": build, "source": source}, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())

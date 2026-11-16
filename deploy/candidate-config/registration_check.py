#!/usr/bin/env python3
"""Validate one Coder workspace observation against the trusted R8 whitelist.

The observation is a fixture of values Coder/Policy actually produced; user
labels are ignored. Exit 0 only when owner/template/version/build/binding all
match the configured identities and templates.
"""
import argparse
import json
import sys
import uuid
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
    if owner not in ids:
        problems.append("owner is not one of the two verified identities")
    if tid not in templates:
        problems.append("template is not on the approved whitelist")
    elif templates[tid].get("version_id") and templates[tid]["version_id"] != version:
        problems.append("template version is not the pinned version")
    if status not in ("succeeded", "running", "stopped"):
        problems.append("build is not observed as succeeded/running/stopped")
    if not build:
        problems.append("build id is missing")
    if binding.get("workspace_id") != name:
        problems.append("binding workspace id mismatch")
    if binding.get("coder_user_id") != owner:
        problems.append("binding owner mismatch")
    if binding.get("template_id") != tid or binding.get("template_version_id") != version:
        problems.append("binding template/version mismatch")
    expected_ns = "coder-u-" + str(owner)
    if binding.get("namespace") != expected_ns:
        problems.append("binding namespace must be coder-u-<owner>")
    if obs.get("trusted_user_labels"):
        problems.append("user-supplied labels must not be trusted")
    print(json.dumps({"ok": not problems, "problems": problems,
                      "workspace_id": name, "owner": owner, "template": tid,
                      "version": version}, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())

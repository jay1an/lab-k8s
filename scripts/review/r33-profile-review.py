#!/usr/bin/env python3
"""Evaluate the GPU profile with its real Terraform variable defaults and rules."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("/home/jay1an/coder/worktrees/w3-round6-joint"))
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--owner", default="0a985f29-705f-46bb-bf6d-caf0e8915d62")
    args = parser.parse_args()
    owner = str(uuid.UUID(args.owner))
    workspace = args.source / "deploy/coder-pilot/workspace"
    profile = (args.profile or workspace / "profiles/gpu-t4-r33.tfvars").resolve(strict=True)
    source = (workspace / "main.tf").read_text()
    blocks = re.findall(r'(?ms)^variable "[^\"]+" \{.*?^\}', source)
    if not blocks:
        raise ValueError("no real variable definitions found")
    with tempfile.TemporaryDirectory(prefix="r33-profile-review-") as directory:
        config = Path(directory)
        (config / "main.tf").write_text("\n\n".join(blocks))
        # These are the real module's Jupyter and approved-public-volume rules.
        # A fixed environment is substituted for the create form's default here.
        expression = 'jsonencode({jupyter = length(var.image_catalog)>0 ? try(var.environment_jupyterlab[var.default_environment],false) : var.enable_jupyterlab, claims = lookup(var.public_volume_claims,' + json.dumps(owner) + ',[]), gpu_count=var.available_gpu_count, gpu_model=var.gpu_model})\n'
        result = subprocess.run(["/home/jay1an/coder/toolchain/bin/terraform", "console", "-no-color", "-var-file=" + str(profile)],
                                cwd=config, input=expression, text=True, capture_output=True, check=True, timeout=10)
        evaluated = json.loads(json.loads(result.stdout))
    checks = [
        {"name": "GPU-environment-enables-Jupyter-app-and-startup", "passed": evaluated["jupyter"] is True},
        {"name": "approved-pilot-owner-retains-both-readonly-public-claims", "passed": set(evaluated["claims"]) == {"models", "datasets"}},
    ]
    report = {"cluster_writes": False, "evaluated": evaluated, "checks": checks,
              "passed": sum(check["passed"] for check in checks),
              "failed": sum(not check["passed"] for check in checks)}
    output = ROOT / "target/review-r33-profile/review.json"
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(json.dumps(report))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())

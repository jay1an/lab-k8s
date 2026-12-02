#!/usr/bin/env python3
"""Exercise the documented render -> check workflow using only synthetic inputs."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("/home/jay1an/coder/worktrees/w3-round6-joint"))
    args = parser.parse_args()
    tools = args.source / "deploy/candidate-artifacts/r33-gpu-pilot"
    workspace = args.source / "deploy/coder-pilot/workspace"
    image = "lab.local/synthetic-r33@sha256:" + "1" * 64
    results = []
    with tempfile.TemporaryDirectory(prefix="r33f-final-input-") as directory:
        root = Path(directory)
        for name, owner, output in (
            ("rendered-file-outside-source-module", "0a985f29-705f-46bb-bf6d-caf0e8915d62", root / "final.tfvars"),
            ("rendered-file-with-another-explicit-valid-owner", "11111111-1111-4111-8111-111111111111", root / "module/profiles/final.tfvars"),
        ):
            output.parent.mkdir(parents=True, exist_ok=True)
            if output.parent.name == "profiles":
                (output.parent.parent / "main.tf").write_text((workspace / "main.tf").read_text())
            render = subprocess.run([sys.executable, str(tools / "render_gpu_profile.py"),
                                     "--owner", owner, "--image", image, "--out", str(output)],
                                    capture_output=True, text=True, timeout=10)
            check = subprocess.run([sys.executable, str(tools / "check_gpu_profile.py"), "--profile", str(output)],
                                   capture_output=True, text=True, timeout=10)
            results.append({"name": name, "passed": render.returncode == 0 and check.returncode == 0,
                            "render_exit": render.returncode, "check_exit": check.returncode,
                            "check_error": check.stderr[-400:]})
    report = {"synthetic_inputs": True, "cluster_writes": False, "checks": results,
              "passed": sum(result["passed"] for result in results),
              "failed": sum(not result["passed"] for result in results)}
    output = ROOT / "target/review-r33f-final-input/review.json"
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(json.dumps(report))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())

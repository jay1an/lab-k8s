#!/usr/bin/env python3
"""Run only the Runtime SSD creation/retry/expansion probes on an archived ref."""
import argparse
import json
import os
from pathlib import Path
import runpy
import secrets
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
shared = runpy.run_path(str(ROOT / "scripts/review/run-ssd-native-smoke.py"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-ref", required=True)
    args = parser.parse_args()
    ref = shared["commit"](args.runtime_ref)
    output = ROOT / "target/review-ssd-runtime" / ("run-" + secrets.token_hex(4))
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    archive = output / "source"
    shared["archive"](ref, ["services/lab-runtime", "deploy/lab-runtime"], archive)
    shutil.copyfile(ROOT / "scripts/review/fixtures/r16n-runtime-lifecycle_test.go.txt",
                    archive / "services/lab-runtime/internal/controller/coordinator_r16n_test.go")
    env = dict(os.environ, GOTOOLCHAIN="local", GOPROXY="off")
    result = subprocess.run([str(shared["GO"]), "test", "./internal/controller", "-run",
                             "CoordinatorR16N", "-count=1", "-v"],
                            cwd=archive / "services/lab-runtime", env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            timeout=90)
    (output / "flow.log").write_text(result.stdout)
    (output / "results.json").write_text(json.dumps({"ref": ref, "exit": result.returncode}, indent=2) + "\n")
    print("synthetic Runtime evidence: " + str(output))
    print(result.stdout)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())

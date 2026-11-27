#!/usr/bin/env python3
"""Run the single R25 eligibility regression against a disposable source copy."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--source", type=Path, required=True)
args = parser.parse_args()
source = args.source.resolve() / "web/lab-portal"
out = ROOT / "target/review-r25"
out.mkdir(mode=0o700, parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(prefix="portal-", dir=out) as d:
    temp = Path(d)
    for name in ("src", "public"):
        if (source / name).exists():
            shutil.copytree(source / name, temp / name)
    for file in source.iterdir():
        if file.is_file():
            shutil.copy2(file, temp / file.name)
    (temp / "node_modules").symlink_to(source / "node_modules", target_is_directory=True)
    shutil.copy2(HERE / "resources_eligibility.test.tsx", temp / "src/tests/coordinator-r25-eligibility.test.tsx")
    node = "/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin"
    env = {**os.environ, "PATH": node + ":" + os.environ["PATH"]}
    result = subprocess.run([node + "/node", str(temp / "node_modules/vitest/vitest.mjs"), "run",
        "src/tests/coordinator-r25-eligibility.test.tsx", "--reporter=dot"], cwd=temp, env=env,
        capture_output=True, text=True, timeout=40)
    (out / "portal-eligibility.log").write_text(result.stdout + result.stderr)
    plain = re.sub(r"\x1b\[[0-9;]*m", "", result.stdout + result.stderr)
    print("\n".join(line for line in plain.splitlines() if any(text in line for text in
        ("FAIL", "Test Files", "Tests ", "Unable to find", "ineligible", "AssertionError"))))
    raise SystemExit(result.returncode)

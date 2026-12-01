#!/usr/bin/env python3
"""Render the reviewed HomeCard with sanitized live /me.home evidence in a disposable copy."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
bundle = ROOT / "target/prepare-policy-r30k"
source = ROOT / "web/lab-portal"
with tempfile.TemporaryDirectory(prefix="portal-render-", dir=bundle) as directory:
    temp = Path(directory)
    shutil.copytree(source / "src", temp / "src")
    for filename in ("vite.config.ts", "package.json", "tsconfig.json"):
        shutil.copy2(source / filename, temp / filename)
    (temp / "node_modules").symlink_to(source / "node_modules", target_is_directory=True)
    shutil.copy2(ROOT / "scripts/review/r30k-live-home.test.tsx", temp / "src/tests/r30k-live-home.test.tsx")
    node = "/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin"
    env = {**os.environ, "PATH": node + ":" + os.environ["PATH"],
           "R30K_LIVE_OBSERVATIONS": str(bundle / "evidence/portal-summary-live.json")}
    result = subprocess.run([node + "/node", str(temp / "node_modules/vitest/vitest.mjs"), "run",
        "src/tests/r30k-live-home.test.tsx", "--reporter=dot"], cwd=temp, env=env,
        capture_output=True, text=True, timeout=40)
    (bundle / "checks/portal-live-render.log").write_text(result.stdout + result.stderr)
    print(result.stdout + result.stderr)
    raise SystemExit(result.returncode)

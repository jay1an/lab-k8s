#!/usr/bin/env python3
"""An unreadable directory must never be inferred to be empty."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("--source", type=Path, required=True)
args = parser.parse_args()
assert os.geteuid() != 0
root = Path(__file__).resolve().parents[3]
script = args.source.resolve() / "deploy/coder-pilot/workspace/scripts/ensure-dev.sh"
out = root / "target/review-r26"
with tempfile.TemporaryDirectory(prefix="unreadable-", dir=out) as d:
    home = Path(d)
    dev = home / "dev"
    dev.mkdir()
    (dev / "keep").write_text("existing-data")
    original = dev.stat().st_ino
    dev.chmod(0)
    bindir = home / "bin"
    bindir.mkdir()
    wrapper = bindir / "stat"
    wrapper.write_text('''#!/bin/sh
if [ "$1" = -c ] && [ "$2" = %u ] && [ "$3" = "$LAB_HOME/dev" ]; then
  echo 0
else
  exec /usr/bin/stat "$@"
fi
''')
    wrapper.chmod(0o755)
    env = {**os.environ, "LAB_HOME": str(home), "PATH": str(bindir) + ":" + os.environ["PATH"]}
    try:
        process = subprocess.run(["sh", str(script)], env=env, capture_output=True, text=True, timeout=5)
        same = dev.exists() and dev.stat().st_ino == original
        backups = list(home.glob(".dev-before-r26-*"))
        result = {"root_owner_stat_simulated": True, "filesystem_read_permission_real": True,
                  "exit": process.returncode, "original_directory_unchanged": same,
                  "backups": len(backups), "stderr": process.stderr,
                  "passed": process.returncode != 0 and same and not backups}
        (out / "unreadable-dev.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result))
        raise SystemExit(0 if result["passed"] else 1)
    finally:
        for path in [dev, *home.glob(".dev-before-r26-*")]:
            if path.is_dir():
                path.chmod(0o700)

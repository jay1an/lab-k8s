#!/usr/bin/env python3
"""Offline image source checks; does not claim to build or run a Linux container."""
import ast
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.dont_write_bytecode = True
if sys.flags.optimize:
    raise RuntimeError("verification requires Python assertions; disable optimization")
root = Path(__file__).resolve().parent
lock = json.loads((root / "sources.lock.json").read_text())
dockerfile = (root / "cpu/Dockerfile").read_text()
assert dockerfile.splitlines()[0] == "FROM docker.io/" + lock["base"]["repository"] + "@" + lock["base"]["manifestDigest"]
assert (lock["base"]["os"], lock["base"]["architecture"]) == ("linux", "amd64")
for source in lock["apt"]:
    assert source["sha256"] in dockerfile, "APT metadata pin drifted from the source lock"
for path in root.rglob("*.py"):
    ast.parse(path.read_text(), filename=str(path))
subprocess.run(["sh", "-n", str(root / "cpu/lab-workspace")], check=True)
suite = unittest.defaultTestLoader.discover(str(root / "tests"))
result = unittest.TextTestRunner(verbosity=2).run(suite)
if not result.wasSuccessful():
    sys.exit(1)
print("Offline checks passed. Linux image build, NSS runtime, SSH login and volume retention still require container verification.")

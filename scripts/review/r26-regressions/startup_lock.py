#!/usr/bin/env python3
"""Check that the inline Home helper releases its lock before Agent startup."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("--source", type=Path, required=True)
args = parser.parse_args()
assert os.geteuid() != 0, "run as an ordinary user"
repo = Path(__file__).resolve().parents[3]
out = repo / "target/review-r26"
out.mkdir(mode=0o700, parents=True, exist_ok=True)
source = args.source.resolve() / "deploy/coder-pilot/workspace/scripts/ensure-dev.sh"
with tempfile.TemporaryDirectory(prefix="startup-lock-", dir=out) as temporary:
    home = Path(temporary)
    dev = home / "dev"
    dev.mkdir(mode=0o555)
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
    continuation = home / "agent-continuation.py"
    continuation.write_text('''import fcntl,json,os
from pathlib import Path
home=Path(os.environ["LAB_HOME"])
with (home/".r26-dev-repair.lock").open("a") as stream:
    try:
        fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        released=True
    except BlockingIOError:
        released=False
result={"agent_continuation_reached":True,"repair_lock_released":released,
        "fallback_directory_released":not (home/".r26-dev-repair.lock.d").exists()}
(home/"continuation.json").write_text(json.dumps(result))
''')
    inline = home / "startup.sh"
    inline.write_text(source.read_text() + '\n/usr/bin/python3 "$LAB_HOME/agent-continuation.py"\n')
    env = {**os.environ, "LAB_HOME": str(home), "PATH": str(bindir) + ":" + os.environ["PATH"]}
    result = subprocess.run(["sh", str(inline)], env=env, capture_output=True, text=True, timeout=15)
    evidence = json.loads((home / "continuation.json").read_text()) if (home / "continuation.json").exists() else {}
    evidence.update({"exit": result.returncode, "stderr": result.stderr,
                     "root_owner_stat_simulated": True, "filesystem_and_flock_real": True})
    evidence["passed"] = result.returncode == 0 and all(evidence.get(key) for key in
        ("agent_continuation_reached", "repair_lock_released", "fallback_directory_released"))
    (out / "startup-lock.json").write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence))
    for backup in home.glob(".dev-before-r26-*"):
        backup.chmod(0o700)
    raise SystemExit(0 if evidence["passed"] else 1)

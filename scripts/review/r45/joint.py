"""Replay Runtime JSON through Policy HTTP with private loopback PostgreSQL."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
repo = here.parents[2]
pg = runpy.run_path(str(here.parent / "r25-regressions/run-policy.py"))
go = repo.parent / "tools/go/bin/go"
if len(sys.argv) != 3:
    sys.exit("usage: joint.py POLICY_REF RUNTIME_REF")

with tempfile.TemporaryDirectory(dir=repo / "target", prefix="r45-joint-") as path:
    stage = Path(path)
    for service, ref, package, probe in [
        ("lab-policy", sys.argv[1], "httpapi", "receive"),
        ("lab-runtime", sys.argv[2], "homebackup", "emit"),
    ]:
        sha = subprocess.check_output(["git", "rev-parse", "--verify", ref + "^{commit}"], cwd=repo, text=True).strip()
        print(service, sha, flush=True)
        with subprocess.Popen(["git", "archive", sha, "services/" + service], cwd=repo, stdout=subprocess.PIPE) as src:
            subprocess.run(["tar", "-x", "-C", stage], stdin=src.stdout, check=True)
            if src.wait():
                sys.exit("archive failed")
        shutil.copy(here / (probe + "_test.go.txt"), stage / "services" / service / "internal" / package / "r45_joint_test.go")
    env = dict(os.environ, GOPROXY="off", GOTOOLCHAIN="local", R45_JSON=str(stage / "snapshots.json"))
    def check(service, targets, pattern):
        p = subprocess.run([go, "test", "-v", "-count=1", "-run", pattern, *targets],
                           cwd=stage / "services" / service, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        print(p.stdout, flush=True)
        return p.returncode or int("--- SKIP:" in p.stdout or "--- PASS:" not in p.stdout)
    failed = check("lab-runtime", ["./internal/homebackup"], "^TestR45Joint")
    if not (stage / "snapshots.json").exists():
        sys.exit("no Runtime output")
    with pg["isolated_postgres"](stage) as (base, _):
        env["LAB_POLICY_TEST_DSN"] = base + "postgres?sslmode=disable"
        failed |= check("lab-policy", ["./internal/httpapi", "./internal/store"], "R45|R21J|R22TwoNewMembers")
    sys.exit(failed)

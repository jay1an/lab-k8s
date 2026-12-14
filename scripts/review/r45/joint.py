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
if len(sys.argv) not in (3, 4):
    sys.exit("usage: joint.py POLICY_REF RUNTIME_REF [PORTAL_REF]")

with tempfile.TemporaryDirectory(dir=repo / "target", prefix="r45-joint-") as path:
    stage = Path(path)
    for service, ref, package, probe in [
        ("lab-policy", sys.argv[1], "httpapi", "receive"),
        ("lab-runtime", sys.argv[2], "homebackup", "emit"),
    ]:
        sha = subprocess.check_output(["git", "rev-parse", "--verify", ref + "^{commit}"], cwd=repo, text=True).strip()
        print(service, sha, flush=True)
        paths = ["services/" + service]
        if service == "lab-policy":
            paths.append("contracts/r45/samples")
        with subprocess.Popen(["git", "archive", sha, *paths], cwd=repo, stdout=subprocess.PIPE) as src:
            subprocess.run(["tar", "-x", "-C", stage], stdin=src.stdout, check=True)
            if src.wait():
                sys.exit("archive failed")
        shutil.copy(here / (probe + "_test.go.txt"), stage / "services" / service / "internal" / package / "r45_joint_test.go")
    env = dict(os.environ, GOPROXY="off", GOTOOLCHAIN="local", R45_JSON=str(stage / "snapshots.json"), R45_SAMPLES=str(stage / "contracts/r45/samples"))
    def check(service, targets, pattern):
        p = subprocess.run([go, "test", "-v", "-count=1", "-run", pattern, *targets],
                           cwd=stage / "services" / service, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        print(p.stdout, flush=True)
        return p.returncode or int("--- SKIP:" in p.stdout or "--- PASS:" not in p.stdout)
    collector = stage / "services/lab-runtime/internal/homebackup"
    scan = (collector / "collect.go").exists()
    if scan:
        shutil.copy(here / "scan_test.go.txt", collector / "r45_scan_test.go")
    failed = check("lab-runtime", ["./internal/homebackup"], "^TestR45Joint")
    if not (stage / "snapshots.json").exists():
        sys.exit("no Runtime output")
    if scan:
        env["R45_JSON"] += ".scan"
        if not Path(env["R45_JSON"]).is_file():
            sys.exit("missing collector HTTP payloads")
    with pg["isolated_postgres"](stage) as (base, _):
        env["LAB_POLICY_TEST_DSN"] = base + "postgres?sslmode=disable"
        failed |= check("lab-policy", ["./internal/httpapi", "./internal/store"], "R45|R21J|R22TwoNewMembers")
    if len(sys.argv) == 4:
        sha = subprocess.check_output(["git", "rev-parse", "--verify", sys.argv[3] + "^{commit}"], cwd=repo, text=True).strip()
        print("lab-portal", sha, flush=True)
        with subprocess.Popen(["git", "archive", sha, "web/lab-portal", "contracts"], cwd=repo, stdout=subprocess.PIPE) as src:
            subprocess.run(["tar", "-x", "-C", stage], stdin=src.stdout, check=True)
            if src.wait():
                sys.exit("archive failed")
        portal = stage / "web/lab-portal"
        if (portal / "package-lock.json").read_bytes() != (repo / "web/lab-portal/package-lock.json").read_bytes():
            sys.exit("portal dependencies differ")
        (portal / "node_modules").symlink_to(repo / "web/lab-portal/node_modules")
        env["PATH"] = str(repo.parent / "tools/bin") + ":" + env["PATH"]
        failed |= subprocess.run(["npm", "run", "typecheck"], cwd=portal, env=env, timeout=90).returncode
        tests = portal / "src/tests"
        shutil.copy(env["R45_JSON"] + ".views", tests / "r45-settings.json")
        with (tests / "home-backup.test.tsx").open("a") as f:
            f.write("\n" + (here / "display.test.tsx.txt").read_text())
        failed |= subprocess.run(["npm", "run", "test", "--", "src/tests/home-backup.test.tsx"], cwd=portal, env=env, timeout=90).returncode
    sys.exit(failed)

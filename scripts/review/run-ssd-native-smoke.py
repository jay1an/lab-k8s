#!/usr/bin/env python3
"""Run the SSD cross-ref consumers using an owned local synthetic database.

Reads committed product sources into a new target directory. Never edits the
worker checkouts. Uses only the existing 127.0.0.1:55432 synthetic PostgreSQL,
the strict review database helper, cached Go modules, and temporary fake storage.
"""
import argparse
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tarfile


REPO = Path(__file__).resolve().parents[2]
GO = Path("/home/jay1an/coder/tools/go/bin/go")
DBTOOL = REPO / "target/review-r15/dbtool"


def commit(ref):
    return subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"],
        cwd=REPO, text=True).strip()


def archive(ref, paths, destination):
    destination.mkdir()
    data = subprocess.check_output(["git", "archive", ref, *paths], cwd=REPO)
    with tarfile.open(fileobj=io.BytesIO(data)) as package:
        package.extractall(destination, filter="data")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage-ref", required=True)
    parser.add_argument("--policy-ref", required=True)
    parser.add_argument("--runtime-ref", help="also exercise the actual Runtime binding client")
    parser.add_argument("--suite", choices=("native", "lifecycle", "scheduler"), default="native")
    args = parser.parse_args()
    if args.suite != "native" and not args.runtime_ref:
        parser.error("the selected suite requires --runtime-ref")
    refs = {"storage": commit(args.storage_ref), "policy": commit(args.policy_ref)}
    if args.runtime_ref:
        refs["runtime"] = commit(args.runtime_ref)
    if not GO.is_file() or not DBTOOL.is_file():
        raise SystemExit("cached Go and the local review database helper are required")
    output = REPO / "target/review-ssd-native" / ("run-" + secrets.token_hex(4))
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    storage_root, policy_root = output / "storage", output / "policy"
    archive(refs["storage"], ["services/lab-storage", "scripts/storage"], storage_root)
    archive(refs["policy"], ["services/lab-policy", "contracts"], policy_root)
    shutil.copyfile(REPO / "scripts/review/fixtures/r16i-client-envelope.py.txt",
                    storage_root / "services/lab-storage/tests/coordinator_r16i_envelope.py")
    shutil.copyfile(REPO / "scripts/review/fixtures/r16i-native-contract_test.go.txt",
                    policy_root / "services/lab-policy/internal/httpapi/coordinator_r16i_test.go")
    if args.suite == "lifecycle":
        shutil.copyfile(REPO / "scripts/review/fixtures/r16m-backup.py.txt",
                        storage_root / "services/lab-storage/tests/coordinator_r16m_backup.py")
        shutil.copyfile(REPO / "scripts/review/fixtures/r16m-flow_test.go.txt",
                        policy_root / "services/lab-policy/internal/httpapi/coordinator_r16m_test.go")
    if args.suite == "scheduler":
        shutil.copyfile(REPO / "scripts/review/fixtures/r16m-flow_test.go.txt",
                        policy_root / "services/lab-policy/internal/httpapi/coordinator_r16m_test.go")
        shutil.copyfile(REPO / "scripts/review/fixtures/r16p-scheduler_test.go.txt",
                        policy_root / "services/lab-policy/internal/httpapi/coordinator_r16p_test.go")
    (output / "refs.json").write_text(json.dumps(refs, indent=2) + "\n")
    env = os.environ.copy()
    env.update({"GOTOOLCHAIN": "local", "GOPROXY": "off",
                "LAB_STORAGE_REPO": str(storage_root),
                "R16G_STORAGE_REVIEW_ROOT": str(storage_root)})
    if args.runtime_ref:
        runtime_root = output / "runtime"
        archive(refs["runtime"], ["services/lab-runtime", "deploy/lab-runtime"], runtime_root)
        helper = runtime_root / "services/lab-runtime/cmd/coordinator-ssd-binding/main.go"
        helper.parent.mkdir(parents=True)
        shutil.copyfile(REPO / "scripts/review/fixtures/r16k-runtime-binding.go.txt", helper)
        binary = output / "runtime-binding-client"
        build = subprocess.run([str(GO), "build", "-o", str(binary),
                                "./cmd/coordinator-ssd-binding"],
                               cwd=runtime_root / "services/lab-runtime", env=env,
                               text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               timeout=120)
        (output / "runtime-build.log").write_text(build.stdout)
        if build.returncode != 0:
            raise SystemExit("actual Runtime client build failed; see " + str(output))
        env["COORDINATOR_SSD_RUNTIME_CLIENT"] = str(binary)
    results = []
    created = False
    name = "r15_review_" + secrets.token_hex(4)
    print("synthetic evidence: " + str(output), flush=True)
    try:
        if args.suite != "scheduler":
            unit_name = "coordinator_r16m_backup" if args.suite == "lifecycle" else "coordinator_r16i_envelope"
            unit = subprocess.run(["python3", "-m", "unittest", unit_name, "-v"],
                                  cwd=storage_root / "services/lab-storage/tests", env=env,
                                  text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  timeout=30)
            (output / "client.log").write_text(unit.stdout)
            results.append({"check": "backup-same-second" if args.suite == "lifecycle" else "native-client-envelope", "exit": unit.returncode})
        subprocess.run([str(DBTOOL), "create", name], check=True, timeout=20)
        created = True
        env["LAB_POLICY_TEST_DSN"] = (
            "postgres://labpolicy@127.0.0.1:55432/" + name + "?sslmode=disable")
        case = {"native": "CoordinatorR16I", "lifecycle": "CoordinatorR16M", "scheduler": "CoordinatorR16P"}[args.suite]
        flow = subprocess.run([str(GO), "test", "./internal/httpapi", "-run", case, "-count=1", "-v"],
                              cwd=policy_root / "services/lab-policy", env=env,
                              text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=120)
        (output / "flow.log").write_text(flow.stdout)
        check = {"native": "actual-api-storage-consumers", "lifecycle": "sync-clock-and-node-scope", "scheduler": "automatic-sync-scheduler"}[args.suite]
        results.append({"check": check, "exit": flow.returncode})
    finally:
        if created:
            subprocess.run([str(DBTOOL), "drop", name], check=True, timeout=20)
        (output / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, ensure_ascii=False), flush=True)
    return 1 if any(result["exit"] != 0 for result in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())

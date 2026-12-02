#!/usr/bin/env python3
"""Reproduce the W2 actual GPU decide JSON in an owned temp copy/loopback PG."""
import argparse, importlib.util, json, os, pathlib, shutil, subprocess, sys, tempfile, uuid
ROOT = pathlib.Path("/home/jay1an/coder/development")
GO = "/home/jay1an/coder/tools/go/bin/go"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--w2", type=pathlib.Path, default=ROOT)
    ap.add_argument("--out", type=pathlib.Path, required=True)
    a = ap.parse_args()
    producer = pathlib.Path(__file__).with_name("w3_r33_actual_test.go")
    spec = importlib.util.spec_from_file_location("w3_pg", ROOT / "scripts/review/r25-regressions/run-policy.py")
    pg = importlib.util.module_from_spec(spec); spec.loader.exec_module(pg)
    out = a.out.resolve(); out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="w3-r33-w2-") as directory:
        source = pathlib.Path(directory) / "lab-policy"
        shutil.copytree(a.w2 / "services/lab-policy", source,
                        ignore=shutil.ignore_patterns(".git", "node_modules", "coverage.out"))
        shutil.copy2(producer, source / "internal/httpapi/w3_r33_actual_test.go")
        with pg.isolated_postgres(out.parent) as (base, env):
            db = "w3r33_" + uuid.uuid4().hex[:12]
            subprocess.run([str(pg.PG), base + "postgres?sslmode=disable", "-v", "ON_ERROR_STOP=1", "-tAc", "CREATE DATABASE " + db], env=env, check=True, capture_output=True)
            try:
                test_env = {**env, "GOTOOLCHAIN": "local", "GOPROXY": "off",
                            "LAB_POLICY_TEST_DSN": base + db + "?sslmode=disable",
                            "R33_ACTUAL_DECISION": str(out)}
                r = subprocess.run([GO, "test", "./internal/httpapi", "-run", "TestW3R33ActualGPUDecision", "-count=1", "-v"],
                                   cwd=source, env=test_env, capture_output=True, text=True, timeout=90)
                if r.returncode != 0:
                    print(r.stdout[-3000:] + r.stderr[-2000:], file=sys.stderr); return 2
            finally:
                subprocess.run([str(pg.PG), base + "postgres?sslmode=disable", "-tAc", "DROP DATABASE " + db + " WITH (FORCE)"], env=env, capture_output=True)
    if not out.is_file():
        print("producer did not write a decision", file=sys.stderr); return 2
    payload = json.loads(out.read_text())
    if payload.get("allow") is not True or not payload.get("constraints", {}).get("gpu_type_id"):
        print("unexpected producer decision", file=sys.stderr); return 2
    print(json.dumps({"status": "captured", "out": str(out), "gpu_type_id": payload["constraints"]["gpu_type_id"]}))
    return 0
if __name__ == "__main__": sys.exit(main())

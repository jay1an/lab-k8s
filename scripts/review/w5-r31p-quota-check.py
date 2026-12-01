#!/usr/bin/env python3
"""W5 short check for the R31N public-PVC quota handoff (no product changes)."""
import json, pathlib, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "target/review-r31n-quota"
GO = "/home/jay1an/coder/tools/go/bin/go"
REF = "c7608b54083355224d88ea1ce55d753dcd06d33c"

def run(args, cwd, env=None):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=120, env=env)

def main():
    ref = run(["git", "cat-file", "-e", REF], ROOT)
    if ref.returncode != 0:
        raise SystemExit("frozen source ref is missing")
    review = json.loads((OUT / "review.json").read_text())
    if review.get("policy") != 0 or review.get("runtime") != 0:
        raise SystemExit("accepted quota runner did not pass")
    desired = json.loads((OUT / "actual-desired.json").read_text())
    users = {u["user_id"]: u for u in desired.get("users", [])}
    expected = {
        "11111111-1111-4111-8111-111111111111": (1 << 30, ["models", "datasets"]),
        "22222222-2222-4222-8222-222222222222": (100 << 30, ["models", "datasets"]),
        "33333333-3333-4333-8333-333333333333": (1 << 30, []),
    }
    for owner, (home, claims) in expected.items():
        user = users.get(owner)
        if user is None or user.get("quota", {}).get("home_storage_bytes") != home:
            raise SystemExit("actual desired Home changed for " + owner)
        if user.get("public_volume_claims") != claims:
            raise SystemExit("actual desired public claims mismatch for " + owner)
    import os
    env = dict(os.environ, GOTOOLCHAIN="local", GOPROXY="off", PATH="/home/jay1an/coder/tools/go/bin:" + os.environ.get("PATH", "/usr/bin"))
    got = run([GO, "test", "./internal/project", "./internal/controller", "-run", "TestPublicClaims", "-count=1"],
              ROOT / "services/lab-runtime", env=env)
    if got.returncode != 0:
        print(got.stdout + got.stderr, file=sys.stderr)
        raise SystemExit("W3 PublicClaims targets did not pass")
    print(json.dumps({"decision": "PASS", "frozen_ref": REF,
                      "policy": review["policy"], "runtime": review["runtime"],
                      "owners": {k: {"home_bytes": v[0], "public_claims": v[1]} for k,v in expected.items()},
                      "w3_public_claim_tests": "pass", "product_changes": 0}, indent=2))
    return 0
if __name__ == "__main__":
    sys.exit(main())

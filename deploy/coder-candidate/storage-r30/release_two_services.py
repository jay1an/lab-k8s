#!/usr/bin/env python3
"""Prepare/check/publish only Policy+Portal using the accepted R25 operator.

The accepted script already performs fresh PVC/running-Pod baselines, Deployment
identity/spec/resourceVersion checks, server dry-run, private Policy backup and
rollout verification. This wrapper pins the R30 bundle/scope; it does not touch
Runtime, Coder, templates, helper, gateway, workspaces or storage claims.
"""
import argparse, json, pathlib, subprocess, sys

EXPECTED = {"lab-policy", "lab-portal"}

def inspect(bundle, repo):
    rows = json.loads((bundle / "images.json").read_text())
    if len(rows) != 2 or {r["name"] for r in rows} != EXPECTED:
        raise ValueError("bundle must contain exactly Policy and Portal images")
    ref = (bundle / "SOURCE_REF").read_text().strip()
    if len(ref) != 40 or any(r.get("source_ref") != ref for r in rows):
        raise ValueError("bundle source_ref is not the frozen source")
    for row in rows:
        if not str(row.get("image", "")).endswith("@" + row.get("manifest_digest", "")):
            raise ValueError("image/digest mismatch")
    script = repo / "deploy/coder-candidate/home-pilot-r22/operator/portal_release_r25.py"
    if not script.is_file():
        raise ValueError("accepted R25 release operator is missing")
    return script, rows

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase", choices=["prepare", "check", "publish"])
    ap.add_argument("--bundle", type=pathlib.Path, required=True)
    ap.add_argument("--repo", type=pathlib.Path, default=pathlib.Path("/home/jay1an/coder/development"))
    a = ap.parse_args()
    try:
        script, rows = inspect(a.bundle.resolve(strict=True), a.repo.resolve(strict=True))
        if a.phase == "publish":
            marker = a.bundle / "checks/host-installed.json"
            if not marker.is_file():
                raise ValueError("complete the combined host install before publishing")
            installed = json.loads(marker.read_text())
            ref = (a.bundle / "SOURCE_REF").read_text().strip()
            if (installed.get("source_ref") != ref or installed.get("observer_installed") is not True
                    or installed.get("kernel_quota_checked") is not True or installed.get("count") != 2):
                raise ValueError("host install marker is incomplete or belongs to another source")
    except Exception as exc:
        print(json.dumps({"decision": "REFUSED", "reason": str(exc)}), file=sys.stderr)
        return 2
    cmd = [sys.executable, str(script), a.phase, "--bundle", str(a.bundle)]
    result = subprocess.run(cmd, cwd=str(script.parent), timeout=300)
    return result.returncode

if __name__ == "__main__":
    sys.exit(main())

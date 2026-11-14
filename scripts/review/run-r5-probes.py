#!/usr/bin/env python3
"""Run coordinator R5 acceptance cases without changing application code.

Known failures are intentional evidence until the workers fix the behavior.
Only temporary test files owned by this invocation are removed on exit.
"""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--section", choices=["all", "resources", "policy", "portal"], default="all")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    out = root / "target/review-round5"
    out.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    node_dir = Path("/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin")
    if node_dir.is_dir():
        env["PATH"] = str(node_dir) + os.pathsep + env.get("PATH", "")
    go = shutil.which("go", path=env.get("PATH")) or "/home/jay1an/coder/tools/go/bin/go"
    gofmt = str(Path(go).with_name("gofmt"))
    sections = {
        "resources": (
            "services/lab-resources",
            [("resources-r5-regressions_test.go.txt", "services/lab-resources/coordinator_r5_review_test.go")],
            [go, "test", "-count=1", "-run", "TestCoordinatorR5", "-v", "."],
        ),
        "policy": (
            "services/lab-policy",
            [
                ("policy-r5-regressions_test.go.txt", "services/lab-policy/internal/httpapi/coordinator_r5_review_test.go"),
                ("coderaccess-r5-regressions_test.go.txt", "services/lab-policy/internal/coderaccess/coordinator_r5_review_test.go"),
            ],
            [go, "test", "-count=1", "-run", "TestCoordinatorR5", "-v", "./internal/httpapi", "./internal/coderaccess"],
        ),
        "portal": (
            "web/lab-portal",
            [("portal-r5-regressions.test.tsx.txt", "web/lab-portal/src/tests/coordinator-r5-review.test.tsx")],
            ["node_modules/.bin/vitest", "run", "src/tests/coordinator-r5-review.test.tsx", "--reporter=verbose"],
        ),
    }
    failed = False
    for name, (cwd, pairs, command) in sections.items():
        if args.section not in ("all", name):
            continue
        created = []
        try:
            for source, destination in pairs:
                path = root / destination
                if path.exists():
                    raise RuntimeError(f"Refusing to overwrite existing test file: {path}")
                body = (root / "scripts/review" / source).read_bytes()
                if source.endswith(".go.txt"):
                    body = subprocess.run([gofmt], input=body, capture_output=True, check=True).stdout
                path.write_bytes(body)
                created.append(path)
            result = subprocess.run(command, cwd=root / cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            (out / f"{name}-regressions.log").write_text(result.stdout)
            print(f"{name}: exit {result.returncode}; log {out / (name + '-regressions.log')}", flush=True)
            failed |= result.returncode != 0
        finally:
            for path in created:
                path.unlink()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

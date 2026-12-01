#!/usr/bin/env python3
"""Verify the normal workspace startup invokes the shared ensure-dev routine."""
import pathlib, re, sys
root = pathlib.Path(__file__).resolve().parent.parent
main = (root / "main.tf").read_text()
script = (root / "scripts" / "ensure-dev.sh").read_text()
checks = {
    "startup marker": "R26 workspace startup" in script,
    "LAB_HOME before script": 'LAB_HOME="$HOME"; export LAB_HOME' in main,
    "shared file call": 'file("${path.module}/scripts/ensure-dev.sh")' in main,
    "before agent init": main.index('file("${path.module}/scripts/ensure-dev.sh")') < main.index('${coder_agent.workspace.init_script}'),
    "prepend workspace bin preserving PATH": 'export PATH="/tmp/coder-bin:$PATH"' in main,
}
for key, ok in checks.items():
    if not ok:
        print(f"FAIL {key}")
        sys.exit(1)
print("workspace startup check OK: shared non-root ensure-dev is called before agent init")

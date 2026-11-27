#!/usr/bin/env python3
"""Verify the normal workspace startup and the Runtime init use one dev routine."""
import pathlib, re, sys
root = pathlib.Path(__file__).resolve().parent.parent
repo = root.parents[2]
main = (root / "main.tf").read_text()
script = (root / "scripts" / "ensure-dev.sh").read_text()
go = (repo / "services/lab-runtime/internal/controller/home_init.go").read_text()
match = re.search(r"script := `LAB_HOME=/home\n(.*?)`", go, re.S)
checks = {
    "workspace startup marker": "R26 workspace startup" in script,
    "LAB_HOME before script": 'LAB_HOME="$HOME"; export LAB_HOME' in main,
    "shared file call": 'file("${path.module}/scripts/ensure-dev.sh")' in main,
    "before agent init": main.index('file("${path.module}/scripts/ensure-dev.sh")') < main.index('${coder_agent.workspace.init_script}'),
    "init/workspace script parity": match is not None and match.group(1) == script,
}
for key, ok in checks.items():
    if not ok:
        print(f"FAIL {key}")
        sys.exit(1)
print("workspace/init dev routine parity OK: shared source, startup call before agent")

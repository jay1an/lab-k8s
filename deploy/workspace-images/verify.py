#!/usr/bin/env python3
"""Validate workspace image metadata and recipe invariants (no build, no network)."""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from offline_inputs import gpu_bases


def main():
    problems = []
    versions = json.loads((ROOT / "versions.json").read_text())
    try:
        gpu_bases(versions["series"])
        agents = versions["series"]["cpu-dev"]["image"]["agentsLayerSha256"]
        if not re.fullmatch(r"[a-f0-9]{64}", agents):
            problems.append("missing CPU agent layer checksum")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        problems.append(f"offline image inputs: {exc}")
    tools = versions["series"]["cpu-dev"]["tools"]
    for name, tool in tools.items():
        version = str(tool.get("version", ""))
        if not version or "latest" in version.lower() or version.startswith(("^", "~", "*")):
            problems.append("tool %s is not pinned" % name)
    for name in ("codex", "claude", "dsh"):
        if not tools[name]["install"].startswith("/opt/lab-tools/"):
            problems.append(name + " must install under /opt/lab-tools")
    if versions["policies"]["noLatestAtRuntime"] is not True:
        problems.append("runtime latest downloads must be disabled")
    types = json.loads((ROOT / "gpu-types.json").read_text())["types"]
    seen = set()
    for item in types:
        if item["gpu_type_id"] in seen:
            problems.append("duplicate gpu_type_id")
        seen.add(item["gpu_type_id"])
        if not isinstance(item["memoryBytes"], int) or item["memoryBytes"] <= 0:
            problems.append("bad memory for " + item["gpu_type_id"])
        if item.get("physical") and item["gpu_type_id"] != "tesla-t4-16gb":
            problems.append("only T4 may be physical")
        if item.get("physical") and item.get("synthetic"):
            problems.append("physical type cannot be synthetic")
        if not item.get("physical") and not item.get("synthetic"):
            problems.append("non-physical type must be marked synthetic")
    dockerfile = (ROOT / "cpu-dev/Dockerfile").read_text()
    if "npx" in dockerfile:
        problems.append("Dockerfile must not use npx")
    for line in dockerfile.splitlines():
        if "npm install" in line and "--offline" not in line:
            problems.append("npm installs in the image must be --offline or COPYed")
            break
    if "curl " in dockerfile or "npm install " in dockerfile.replace("npm install --offline", ""):
        problems.append("Dockerfile must use only the offline npm closure")
    if "npm install" in dockerfile and "--offline" not in dockerfile:
        problems.append("npm installs in the image must be --offline or COPYed")
    if "/etc/passwd" in dockerfile:
        problems.append("must not write the system passwd")
    if "\nENTRYPOINT " in dockerfile:
        problems.append("base entrypoint must be preserved")
    report = {"version": 1, "ok": not problems, "problems": problems,
              "tools": sorted(tools), "gpuTypes": len(types),
              "physicalGpuTypes": [t["gpu_type_id"] for t in types if t.get("physical")]}
    print(json.dumps(report, indent=1, sort_keys=True))
    return 0 if not problems else 1

if __name__ == "__main__":
    sys.exit(main())

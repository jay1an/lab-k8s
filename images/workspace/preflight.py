#!/usr/bin/env python3
"""Inventory local tools without connecting to an engine or external server."""
import json
import platform
import shutil

print(json.dumps({
    "hostSystem": platform.system(),
    "hostArchitecture": platform.machine(),
    "tools": {name: shutil.which(name) for name in ["docker", "podman", "nerdctl", "buildctl", "buildah", "colima", "limactl", "ssh", "ssh-keygen"]},
    "note": "Tool presence is not an engine/build/amd64-emulation readiness check. No daemon has been contacted."
}, indent=2))

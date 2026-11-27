#!/usr/bin/env python3
"""One operator step: import two images and install the reviewed Coder UI assets."""
import argparse
import fcntl
import grp
import json
import os
from pathlib import Path
import shutil
import signal
import ssl
import subprocess
import sys
import tempfile
import urllib.request

from host_import import inspect
from routes_r24 import upgrade_routes

CURRENT = Path("/etc/lab-portal")
PREVIOUS = Path("/opt/lab-portal/releases/lab-candidate-nav-r12w4-fe22521")
DEST = Path("/opt/lab-portal/releases/lab-candidate-ui-r24")
UNIT = "lab-portal-gateway.service"
HOST = "https://coder-candidate.lab.internal"


def command(args):
    r = subprocess.run([str(v) for v in args], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError("command failed: " + str(args[0]) + ": " + r.stderr[-1500:])
    return r.stdout


def switch(target):
    with tempfile.TemporaryDirectory(prefix=".r24-link-", dir=CURRENT.parent) as d:
        link = Path(d) / "link"
        link.symlink_to(target)
        link.replace(CURRENT)


def asset_inputs(bundle):
    mapping = json.loads((bundle / "coder-ui/overlay-map.json").read_text())
    expected = {"/assets/index-qvI9HJFv.js", "/assets/index-9dyBvm7O.css"}
    if set(mapping) != expected:
        raise ValueError("unexpected fixed-version entry map")
    root = bundle / "coder-ui/site/assets"
    files = list(root.iterdir())
    if not files or any(not f.is_file() or f.is_symlink() or f.suffix == ".map" for f in files):
        raise ValueError("production assets must be regular files without source maps")
    for name in mapping.values():
        if Path(name).name != name or not (root / name).is_file():
            raise ValueError("a mapped entry is absent or has an invalid path")
    return mapping, root, files


def public_check(bundle, mapping, assets):
    context = ssl.create_default_context(cafile=str(bundle / "tools/candidate-ca.crt"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))
    def fetch(path):
        with opener.open(HOST + path, timeout=15) as response:
            return response.read()
    if not json.loads(fetch("/api/v2/buildinfo"))["version"].startswith("v2.38.7"):
        raise ValueError("running official Coder version differs")
    for path, name in mapping.items():
        if fetch(path) != (assets / name).read_bytes():
            raise ValueError("public asset does not match the prepared entry")


def record(bundle):
    path = bundle / "checks/host-updated.json"
    path.write_text(json.dumps({"host_updated": True, "imported": True, "count": 2,
        "coder_ui_updated": True, "services_updated": False, "previous_release": str(PREVIOUS),
        "release": str(DEST), "non_asset_routes_preserved": True}, indent=2) + "\n")
    path.chmod(0o644)  # public references only; parent is the operator's private directory


def stage(bundle, original, mapping, assets):
    config = upgrade_routes(original, mapping, DEST / "site")
    if DEST.exists():
        if DEST.is_symlink() or DEST.stat().st_uid != 0 or json.loads((DEST / "caddy.json").read_text()) != config:
            raise ValueError("the staged release differs; retain it and inspect")
        return
    gid = grp.getgrnam("lab-portal-gateway").gr_gid
    with tempfile.TemporaryDirectory(prefix=".r24-stage-", dir=PREVIOUS.parent) as directory:
        staged = Path(directory) / "release"
        staged.mkdir(mode=0o750)
        os.chown(staged, 0, gid)
        for child in PREVIOUS.iterdir():
            if child.name not in ("caddy.json", "site"):
                (staged / child.name).symlink_to(child)
        target = staged / "site/assets"
        target.mkdir(parents=True)
        # Existing browsers may still request an old lazy chunk: keep those files.
        for source in (PREVIOUS / "site/assets", assets):
            for file in source.iterdir():
                if file.is_symlink() or not file.is_file():
                    raise ValueError("unexpected asset directory entry")
                if file.suffix != ".map":
                    shutil.copy2(file, target / file.name)
        for path in [staged / "site", target, *target.iterdir()]:
            os.chown(path, 0, gid)
            path.chmod(0o750 if path.is_dir() else 0o640)
        config_file = staged / "caddy.json"
        config_file.write_text(json.dumps(config, indent=2) + "\n")
        os.chown(config_file, 0, gid)
        config_file.chmod(0o640)
        command([PREVIOUS / "caddy", "validate", "--config", config_file])
        staged.rename(DEST)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--execute", action="store_true")
    args = p.parse_args()
    bundle = args.bundle.resolve(strict=True)
    inspect(bundle)
    mapping, assets, files = asset_inputs(bundle)
    current = CURRENT.resolve(strict=True)
    if current not in (PREVIOUS, DEST):
        raise ValueError("gateway release changed outside this update")
    if not args.execute:
        print(json.dumps({"checked": True, "count": 2, "assets": len(files), "executed": False,
                          "protected_gateway_validation": "performed in the operator terminal"}))
        return 0
    if os.geteuid() != 0:
        raise ValueError("run in the operator terminal with sudo; do not send passwords")
    def interrupted(_signum, _frame):
        raise InterruptedError("operator host step interrupted")
    signal.signal(signal.SIGTERM, interrupted)
    with Path("/run/lock/lab-candidate-a1.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if CURRENT.resolve(strict=True) != current:
            raise ValueError("gateway changed while acquiring its lock")
        if current == DEST:
            command([sys.executable, bundle / "tools/host_import.py", "--bundle", bundle, "--execute"])
            public_check(bundle, mapping, assets)
            record(bundle)
        else:
            original = json.loads((PREVIOUS / "caddy.json").read_text())
            stage(bundle, original, mapping, assets)
            command([sys.executable, bundle / "tools/host_import.py", "--bundle", bundle, "--execute"])
            if CURRENT.resolve(strict=True) != PREVIOUS or json.loads((PREVIOUS / "caddy.json").read_text()) != original:
                raise ValueError("gateway configuration changed during staging")
            try:
                switch(DEST)
                command(["systemctl", "restart", UNIT])
                command(["systemctl", "is-active", "--quiet", UNIT])
                public_check(bundle, mapping, assets)
            except BaseException:
                switch(PREVIOUS)
                command(["systemctl", "restart", UNIT])
                raise
            record(bundle)
    print(json.dumps({"host_updated": True, "imported": True, "count": 2,
                      "coder_ui_updated": True, "services_updated": False}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        raise SystemExit("R24 host step stopped; retain data and inspect: " + str(exc))
